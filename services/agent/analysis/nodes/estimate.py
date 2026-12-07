"""⑤-2 estimate: 직접 근거가 없는 주장의 분해추정(#497, 지침 prompts/estimate.md).

다시 찾기가 끝났는데도 `부족`인 주장 중 숫자 근거 후보가 있는 것만 다룬다. LLM은 산식, 피연산자의 cite, 가정만
제안한다. 피연산자 값은 코드가 근거 줄에서 가져오거나 근거 글에 그 숫자가 있는지 확인하고, 단위 변환과 계산은
코드가 한다(루트 AGENTS.md 4장). 추정은 사실(fact)이 아니라서 판정을 올리지 않는다(`부족` 유지).
결과는 주장의 `estimate` 칸에 두고, verify가 `basis: "estimate"`로 낸다.
"""

import ast
import math
import operator
import re
import time
from typing import Any

from job_shell.jobs.pipeline import PipelineError
from pydantic import BaseModel, ConfigDict, Field
from prediction.pipeline import numbers, unsupported

from analysis.common import TO_BIL, UNIT, fmt
from analysis.llm import LLM, call_json
from analysis.nodes.judge import code_ok
from analysis.nodes.search import ranked

ESTIMATE_DEADLINE_WARNING = "실행 시간 상한을 넘어 분해추정을 건너뛰었습니다."
ESTIMATE_FAILED_WARNING = "분해추정을 만들지 못한 주장이 있습니다."
MAX_ESTIMATES = 6  # 한 실행에서 분해추정할 주장 수 상한
MAX_ESTIMATE_CANDIDATES = 20
MAX_OPERANDS = 6
MAX_ASSUMPTIONS = 3
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,15}$")
# 산식에 쓸 수 있는 상수: 분기·반기·월 환산. 그 밖의 숫자는 가정(assumptions)으로 드러내야 한다
CONSTANTS = frozenset({1, 2, 3, 4, 6, 12})
# 금액 단위 → 십억원 배수. 문서 글의 "450억"·"1.2조"처럼 원을 뺀 표기도 받는다
MONEY = {**TO_BIL, "억": 0.1, "조": 1000.0}
RESULT_UNITS = (UNIT, "%", "배", "없음")
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_DIGIT = re.compile(r"\d")


class OperandOut(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str
    cite: str
    value: float | None = Field(default=None, allow_inf_nan=False)
    unit: str | None = None


class AssumptionOut(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str
    value: float = Field(allow_inf_nan=False)
    unit: str | None = None
    reason: str = Field(min_length=1)


class EstimateOut(BaseModel):
    model_config = ConfigDict(extra="ignore")
    possible: bool
    target: str = ""
    formula: str = ""
    operands: list[OperandOut] = Field(default_factory=list)
    assumptions: list[AssumptionOut] = Field(default_factory=list)
    unit: str = ""
    why: str | None = None


class EstimateRejected(ValueError):
    """제안한 추정을 코드 규칙으로 받을 수 없다. 사유는 LLM에 한 번 알려 다시 쓰게 한다."""


def has_number(line: dict[str, Any]) -> bool:
    return line.get("value") is not None or bool(_DIGIT.search(line.get("text") or ""))


def estimable(claim: dict[str, Any], lines: dict[str, dict[str, Any]]) -> bool:
    """분해추정 대상: 부족 판정이고 숫자가 있는 근거 후보가 하나 이상 있다."""
    return claim.get("verdict") == "부족" and any(c in lines and has_number(lines[c]) for c in claim.get("candidates") or [])


def _scale(value: float, unit: str | None) -> tuple[float, str]:
    """계산에 쓸 값과 종류. 금액은 십억원, %는 비율(0.1), 나머지는 그대로."""
    if unit in MONEY:
        return value * MONEY[unit], "money"
    if unit in ("%", "%p"):
        return value / 100, "ratio"
    return value, "plain"


def evaluate(formula: str, values: dict[str, float]) -> float:
    """사칙연산 산식을 계산한다. 이름은 values 안의 것만, 상수는 CONSTANTS만 쓴다. eval을 쓰지 않는다."""
    try:
        tree = ast.parse(formula, mode="eval")
    except SyntaxError:
        raise EstimateRejected("formula는 사칙연산 산식이어야 합니다.") from None

    def walk(node: ast.AST) -> float:
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            left, right = walk(node.left), walk(node.right)
            if isinstance(node.op, ast.Div) and right == 0:
                raise EstimateRejected("0으로 나누는 산식입니다.")
            return _OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            v = walk(node.operand)
            return -v if isinstance(node.op, ast.USub) else v
        if isinstance(node, ast.Name):
            if node.id not in values:
                raise EstimateRejected(f"formula의 이름 '{node.id}'이 operands·assumptions에 없습니다.")
            return values[node.id]
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            if node.value not in CONSTANTS:
                raise EstimateRejected(f"상수 {node.value}는 쓸 수 없습니다. 가정(assumptions)으로 드러내세요.")
            return float(node.value)
        raise EstimateRejected("formula에는 이름, 허용 상수, + - * /, 괄호만 쓸 수 있습니다.")

    return walk(tree.body)


def _formula_names(formula: str) -> set[str]:
    try:
        return {n.id for n in ast.walk(ast.parse(formula, mode="eval")) if isinstance(n, ast.Name)}
    except SyntaxError:
        return set()


def _operand_value(op: OperandOut, line: dict[str, Any]) -> tuple[float, str | None]:
    """피연산자 값. 공시 셀·문서 수치는 근거 줄의 값(코드가 단위를 바꾼 값)을 쓴다. 문서 문장은 LLM이 고른 값이
    그 문장에 같은 단위로 있어야 한다."""
    if line.get("value") is not None:
        return float(line["value"]), line.get("unit")
    if op.value is None:
        raise EstimateRejected(f"{op.cite}는 문서 문장이라 value와 unit을 문장에 적힌 그대로 써야 합니다.")
    unit = (op.unit or "").strip() or None
    found = numbers(f"{line.get('label') or ''} {line.get('text') or ''}")
    if not any(v == op.value and (u == unit or (unit is None and u is None)) for _, v, u, _, _ in found):
        raise EstimateRejected(f"{op.cite}의 문장에 {op.value:g}{unit or ''}이 없습니다.")
    return op.value, unit


def build_estimate(out: EstimateOut, lines: dict[str, dict[str, Any]], flags: dict[str, dict[str, bool]]) -> dict[str, Any]:
    """LLM 제안 → 코드가 계산한 추정. 규칙을 어기면 EstimateRejected."""
    formula = out.formula.strip()
    if not formula:
        raise EstimateRejected("formula가 비었습니다.")
    if not 1 <= len(out.operands) <= MAX_OPERANDS:
        raise EstimateRejected(f"operands는 1개 이상 {MAX_OPERANDS}개 이하여야 합니다.")
    if len(out.assumptions) > MAX_ASSUMPTIONS:
        raise EstimateRejected(f"assumptions는 {MAX_ASSUMPTIONS}개 이하여야 합니다.")
    unit = out.unit.strip()
    if unit not in RESULT_UNITS:
        raise EstimateRejected(f"unit은 {', '.join(RESULT_UNITS)} 중 하나여야 합니다.")
    names = [o.name for o in out.operands] + [a.name for a in out.assumptions]
    if len(set(names)) != len(names) or not all(NAME_RE.match(n) for n in names):
        raise EstimateRejected("이름은 영문 소문자로 시작하는 서로 다른 짧은 이름이어야 합니다.")
    if _formula_names(formula) != set(names):
        raise EstimateRejected("operands와 assumptions의 이름을 formula에 모두, 한 번 이상 써야 합니다.")

    values: dict[str, float] = {}
    kinds: set[str] = set()
    operands: list[dict[str, Any]] = []
    for op in out.operands:
        line = lines.get(op.cite)
        if line is None:
            raise EstimateRejected(f"{op.cite}는 후보에 없는 cite입니다.")
        if not code_ok(line, flags.get(op.cite, {})):
            raise EstimateRejected(f"{op.cite}는 수정값이거나 다른 회사 값이라 피연산자로 쓸 수 없습니다.")
        value, op_unit = _operand_value(op, line)
        values[op.name], kind = _scale(value, op_unit)
        kinds.add(kind)
        operands.append({"name": op.name, "cite": op.cite, "label": line["label"], "value": value, "unit": op_unit,
                         "source": line["source"], "publishedDate": line["publishedDate"]})
    assumptions: list[dict[str, Any]] = []
    for a in out.assumptions:
        a_unit = (a.unit or "").strip() or None
        values[a.name], kind = _scale(a.value, a_unit)
        kinds.add(kind)
        assumptions.append({"name": a.name, "value": a.value, "unit": a_unit, "reason": a.reason.strip()})
    if unit == UNIT and "money" not in kinds:
        raise EstimateRejected("결과가 금액(십억원)이면 금액 피연산자가 하나 이상 있어야 합니다.")

    result = evaluate(formula, values)
    if unit == "%":
        result *= 100
    if not math.isfinite(result):
        raise EstimateRejected("계산 결과가 수가 아닙니다.")
    result = round(result, 1)

    # 추정 대상 이름의 숫자도 근거·가정에 있는 것만 쓴다. 아니면 이름을 버린다
    allowed = set().union(*(numbers(f"{o['label']} {o['value']}{o['unit'] or ''}") for o in operands),
                          *(numbers(f"{a['value']}{a['unit'] or ''}") for a in assumptions))
    target = " ".join(out.target.split())
    if not target or unsupported(target, allowed):
        target = "추정값"
    shown = "" if unit == "없음" else unit
    text = f"{target} 추정 {fmt(result)}{shown}"
    if assumptions:
        text += f"(가정 {len(assumptions)}개 포함)"
    return {"target": target, "formula": ast.unparse(ast.parse(formula, mode="eval")), "operands": operands,
            "assumptions": assumptions, "value": result, "unit": unit, "text": text}


def estimate(task: dict[str, Any], llm: LLM) -> dict[str, Any]:
    """task: Send가 넘긴 {"claim", "lines", "userInput", "deadlineAt"}. lines는 이 주장의 후보 줄만 담는다."""
    claim, lines = task["claim"], task["lines"]
    deadline_at = task.get("deadlineAt")
    if deadline_at is not None and time.monotonic() > deadline_at:
        return {"warnings": [ESTIMATE_DEADLINE_WARNING]}
    flags = claim["flags"]
    cites = [c for c in ranked(claim["candidates"], flags) if c in lines and has_number(lines[c])][:MAX_ESTIMATE_CANDIDATES]
    data = {
        "userInput": task.get("userInput"),
        "claim": {k: claim.get(k) for k in ("id", "text", "source", "company", "tags", "need")},
        "candidates": [
            {"cite": c, **{k: lines[c].get(k) for k in ("source", "company", "label", "text", "value", "unit", "period",
                                                        "months", "edited")},
             **flags.get(c, {})}
            for c in cites
        ],
    }
    built: dict[str, Any] = {}

    def check(out: EstimateOut) -> str | None:
        if not out.possible:
            return None
        try:
            built["estimate"] = build_estimate(out, {c: lines[c] for c in cites}, flags)
        except EstimateRejected as e:
            return str(e)
        return None

    try:
        out = call_json(llm, "estimate", data, EstimateOut, check, "분해추정을 만들지 못했습니다.")
    except PipelineError:
        return {"warnings": [ESTIMATE_FAILED_WARNING]}
    if not out.possible or "estimate" not in built:
        return {}
    return {"claims": {claim["id"]: {"estimate": built["estimate"]}}}
