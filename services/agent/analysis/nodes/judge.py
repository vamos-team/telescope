"""⑤ judge: 주장 하나를 판정한다(LLM, 지침 prompts/judge.md). 같은 회차의 주장은 Send로 동시에 부른다.

LLM이 고른 근거 중 후보에 없는 cite는 뺀다. 판정은 코드 규칙(recheck)으로 한 번 더 본다.
"""

import time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from analysis.llm import LLM, call_json
from analysis.nodes.search import ranked
from analysis.state import DEADLINE_WARNING, MAX_EVIDENCE, MAX_RETRIES

Verdict = Literal["충분", "보통", "부족"]


class EvidenceOut(BaseModel):
    model_config = ConfigDict(extra="ignore")
    cite: str
    fit: str = Field(min_length=1)
    ok: bool


class JudgeOut(BaseModel):
    model_config = ConfigDict(extra="ignore")
    evidence: list[EvidenceOut]
    verdict: Verdict
    need: str | None = None
    nextQuery: str | None = None


def code_ok(line: dict[str, Any], flags: dict[str, bool]) -> bool:
    """코드가 아는 사실로 ok를 막는다: 사용자가 고친 값, 다른 회사 값은 직접 근거가 아니다."""
    return not line.get("edited") and flags.get("sameCompany", True)


def _table_of(cite: str) -> str:
    return cite.split("#", 1)[0]


def _origin(cite: str, line: dict[str, Any]) -> tuple[frozenset[str], tuple]:
    """근거 줄의 원본 (공시 표 셀 집합, 표·기간 키). 대시보드 줄은 점의 셀 근거(`cells`)를 쓰고, 셀 근거가 없으면
    조회한 차트(`group`)로 가른다. 표 셀 줄은 자기 cite가 셀이다."""
    if "cells" in line:
        cells = frozenset(line["cells"])
        tables = frozenset(_table_of(c) for c in cells) or frozenset({line["group"]})
        return cells, (tables, line.get("period"))
    return frozenset({cite}), (frozenset({_table_of(cite)}), line.get("period"))


def _independent(a: tuple, b: tuple) -> bool:
    """원본 셀이 겹치지 않고, 표나 기간이 다르다. 같은 공시 셀을 다른 패널·단위로 보여 준 값은 한 근거다."""
    return not (a[0] & b[0]) and a[1] != b[1]


def sufficient(evidence: list[dict[str, Any]], lines: dict[str, dict[str, Any]]) -> bool:
    """충분 조건(judge.md 2절, 설계 문서 6장 ⑤). ok: true 공시 근거가 있고, 다음 중 하나를 채운다.
    ① 고른 근거의 출처가 두 종류 이상 ② ok 공시 근거에 코드가 계산한 증감(change)이 있다
    ③ ok 공시 근거가 둘 이상이고 표나 기간이 다르다.
    여기서 공시 근거는 공시 숫자(표 셀·대시보드)만이다. 공시 원문·잠정실적 조각(`[doc:` cite)은 출처 종류로만 센다(#450)."""
    ok_disclosure = [e["cite"] for e in evidence
                     if e["ok"] and lines[e["cite"]]["source"] == "공시" and not e["cite"].startswith("[doc:")]
    if not ok_disclosure:
        return False
    kinds = {lines[e["cite"]]["source"] for e in evidence}
    compared = any(lines[c].get("change") for c in ok_disclosure)
    origins = [_origin(c, lines[c]) for c in ok_disclosure]
    spread = any(_independent(a, b) for i, a in enumerate(origins) for b in origins[i + 1:])
    return len(kinds) >= 2 or compared or spread


def recheck(verdict: str, evidence: list[dict[str, Any]], lines: dict[str, dict[str, Any]]) -> str:
    """남은 근거로 판정을 다시 본다. LLM 판정보다 높이지 않는다(설계 문서 6장 ⑦-3).
    ok: true 근거가 없으면 부족이다(judge.md 2절). 그래야 다시 찾기가 돈다."""
    if not any(e["ok"] for e in evidence):
        return "부족"
    if verdict == "충분" and not sufficient(evidence, lines):
        return "보통"
    return verdict


def kind_of(line: dict[str, Any]) -> str:
    """근거 후보의 형태(judge.md 입력 `kind`). 공시 표 셀·대시보드 점·문서 수치·문서 글(공시 원문·주석, IR, 뉴스 등)."""
    if "cells" in line or "group" in line:
        return "차트"
    if "row" in line and "col" in line:
        return "표 셀"
    if line.get("value") is not None:
        return "문서 수치"
    return "문서 글"


def judge(task: dict[str, Any], llm: LLM) -> dict[str, Any]:
    """task: Send가 넘긴 {"claim", "lines", "userInput", "deadlineAt"}. lines는 이 주장의 후보 줄만 담는다."""
    claim, lines = task["claim"], task["lines"]
    deadline_at = task.get("deadlineAt")
    if claim["retries"] > 0 and deadline_at is not None and time.monotonic() > deadline_at:
        # 상한이 지난 다시 찾기는 LLM을 부르지 않고 이전 판정을 둔다. 첫 판정은 결과에 판정이 있어야 해서 그대로 부른다
        return {"claims": {claim["id"]: {"nextQuery": None}}, "warnings": [DEADLINE_WARNING]}
    flags = claim["flags"]
    cites = ranked(claim["candidates"], flags)
    retries_left = MAX_RETRIES - claim["retries"]
    data = {
        "userInput": task.get("userInput"),
        "claim": {k: claim[k] for k in ("id", "text", "source", "company", "tags")},
        "candidates": [
            {"cite": c, **{k: lines[c].get(k) for k in ("source", "company", "label", "text", "value", "unit", "period", "months",
                                                "change", "edited")},
             "kind": kind_of(lines[c]), **flags.get(c, {})}
            for c in cites
        ],
        "queries": claim["queries"],
        "retriesLeft": retries_left,
    }
    out = call_json(llm, "judge", data, JudgeOut, fail_message="근거를 판정하지 못했습니다.")

    allowed = set(cites)
    evidence, seen = [], set()
    for e in out.evidence:
        if e.cite not in allowed or e.cite in seen:
            continue
        seen.add(e.cite)
        evidence.append({"cite": e.cite, "fit": e.fit.strip(), "ok": e.ok and code_ok(lines[e.cite], flags.get(e.cite, {}))})
    dropped = sum(1 for e in out.evidence if e.cite not in allowed)
    evidence = evidence[:MAX_EVIDENCE]

    verdict = recheck(out.verdict, evidence, lines)
    next_query = (out.nextQuery or "").strip() or None
    if verdict != "부족" or retries_left <= 0:
        next_query = None
    need = None if verdict == "충분" else ((out.need or "").strip() or None)
    return {"claims": {claim["id"]: {
        "evidence": evidence, "verdict": verdict, "need": need, "nextQuery": next_query,
        "dropped": claim["dropped"] + dropped,
    }}}
