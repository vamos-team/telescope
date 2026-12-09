"""PREDICTION(질문) 파이프라인: ① 입력 조립 → ② 예측모델 → ③ 가정 → ④ 신호 보고서 → ⑤ 질문(LLM) → ⑥ 확인.

문장이 우회 기준(BYPASS_MAX_CHUNKS)을 넘으면 ②를 건너뛰고 ④는 빈 신호 보고서(bypass_report)로 둔다.

설계: docs/ai/agent-prediction.md. 재무 수치와 문서 조각은 retrieval이 주는 함수로 받는다(이 모듈은 DuckDB·Chroma를 열지 않는다).
기준 시점은 JobContext에서만 읽고, 그 이후 자료는 쓰지 않는다. 빈 결과를 전체 자료로 되돌리지 않는다.
"""

import logging
import os
import re
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal, NamedTuple

from job_shell.jobs.pipeline import JobContext, PipelineError
from pydantic import BaseModel, Field

from prediction.model_client import ModelServerClient
from prediction.questions import LLM, Question, QuestionDraft, Report, generate_questions, rewrite_failed
from prediction.schema import FIN_ACCOUNTS, MAX_QUARTERS, PredictionInput, PredictionOutput, SourceType
from prediction.signals import ACCOUNT_NAMES, build_report, bypass_report, llm_view

log = logging.getLogger(__name__)

RESULT_SCHEMA_VERSION = 1
# 학습 때 문장 상한. 넘으면 최근 순으로 고르고, 다른 증권사 리포트는 50일 더 오래된 것으로 친다
MAX_CHUNKS = 160
# 문장이 이 수를 넘으면 예측모델을 거치지 않고 LLM에 바로 넘긴다(PREDICTION_BYPASS_MAX_CHUNKS, 기본 MAX_CHUNKS)
BYPASS_MAX_CHUNKS = MAX_CHUNKS
# 우회 때 LLM에 넘기는 문장 상한. 실제 IR 문장·표 행이 평균 60자 안팎이라 400개면 약 2만 4천 자다
# ponytail: 문장 수 상한. 문장 길이가 크게 늘면 글자 수 예산으로 바꾼다
LLM_MAX_CHUNKS = 400
REPORT_OTHER_PENALTY_DAYS = 50
# 첫 생성이 이보다 오래 걸리면 작업 시간 제한을 넘지 않게 다시 쓰기를 건너뛴다
REWRITE_AFTER_AT_MOST_SECONDS = 150.0

Predict = Callable[[PredictionInput], PredictionOutput]
# 모델에 넣지 않고 LLM 인용 가능 목록(citable)에만 넣는 조각 종류: DART 공시 본문·주석(#497)
CITE_ONLY = "DART"
ChunkType = SourceType | Literal["DART"]
# 인용만 하는 조각을 LLM 인용 가능 목록에 넣는 상한
MAX_CITE_ONLY = 40


class FinRow(BaseModel):
    """대상 회사 재무 수치 한 칸(retrieval). 손익·현금흐름은 연초부터의 누계, 금액은 원.

    cite가 없으면(값은 찾았지만 그 공시의 재무제표 표에서 같은 칸을 못 찾음) 모델 입력에만 쓰고 인용하지 않는다.
    """

    account: str
    period: str = Field(pattern=r"^\d{4}Q[1-4]$")
    value: float = Field(allow_inf_nan=False)
    cite: str | None
    published_date: date


class DocChunk(BaseModel):
    """모델에 넣을 문장 한 개(retrieval). cite는 결과에 나갈 근거 ID다.

    source_type이 `DART`(CITE_ONLY)면 모델에 넣지 않고 LLM 인용 가능 목록에만 넣는다(#497).
    """

    cite: str
    source_type: ChunkType
    published_date: date
    text: str = Field(min_length=1)
    values: list[str] | None = None
    # LLM·인용 가능 목록에 넘길 글. 표 행은 항목·열(분기)·단위를 값에 붙인다(예: "영업이익 4Q24 2,400억원").
    # 없으면 text와 values를 이어 쓴다. 모델 입력(text·values)은 학습 때 형태 그대로 둔다
    cite_text: str | None = None


class Fetched(NamedTuple):
    """공급원이 준 자료와, 결과의 meta.warnings에 남길 사유."""

    items: list[Any]
    warnings: list[str]


# (ctx, dataVersion) → 재무 수치. (ctx, allowedDocuments, 고른 주장) → 문서 조각. 목록만 줘도 되고 Fetched로 경고를 함께 줘도 된다
FinSource = Callable[[JobContext, dict[str, Any] | None], "list[FinRow] | Fetched"]
DocSource = Callable[[JobContext, list[dict[str, Any]], list[dict[str, Any]]], "list[DocChunk] | Fetched"]


def _unpack(got: "list[Any] | Fetched") -> tuple[list[Any], list[str]]:
    return (list(got.items), list(got.warnings)) if isinstance(got, Fetched) else (list(got), [])


@dataclass(frozen=True)
class Target:
    """대상 회사(agent-pipeline.md 2.6 G5). 기본값은 SKT.

    stock_code·stock_name·induty_code는 예측모델 입력, corp_code(DART 고유번호)는 retrieval 조회에 쓴다.
    """

    stock_code: str
    stock_name: str
    induty_code: str
    corp_code: str = "00159023"

    @classmethod
    def from_env(cls) -> "Target":
        return cls(
            stock_code=os.environ.get("PREDICTION_STOCK_CODE") or "017670",
            stock_name=os.environ.get("PREDICTION_STOCK_NAME") or "SK텔레콤",
            induty_code=os.environ.get("PREDICTION_INDUTY_CODE") or "61220",
            corp_code=os.environ.get("PREDICTION_CORP_CODE") or "00159023",
        )


# 캔버스 회사 이름 → 대상 회사(#497). SKB는 비상장이라 모회사 SKT로 예측한다(검토의 company_ok와 같은 묶음).
# 종목코드·DART 고유번호·업종코드(induty_code)는 DART 기업개황 값이다. KT 업종코드는 DART에 세 자리(612)로 있다
COMPANY_TARGETS: dict[str, Target] = {
    "SKT": Target("017670", "SK텔레콤", "61220", "00159023"),
    "SKB": Target("017670", "SK텔레콤", "61220", "00159023"),
    "KT": Target("030200", "KT", "612", "00190321"),
    "LGU+": Target("032640", "LG유플러스", "61220", "00231363"),
}
# 다른 표기 → 캔버스 회사 이름
COMPANY_ALIASES = {"SK텔레콤": "SKT", "SK브로드밴드": "SKB", "LG유플러스": "LGU+", "LGU": "LGU+", "LG U+": "LGU+"}


def _company_key(name: Any) -> str | None:
    if not isinstance(name, str) or not name.strip():
        return None
    key = COMPANY_ALIASES.get(name.strip(), name.strip())
    return key if key in COMPANY_TARGETS else None


def resolve_target(payload: dict[str, Any], default: Target) -> Target:
    """작업의 대상 회사(#497). 검토 주장의 회사 중 가장 많은 것, 없으면 허용 문서의 회사 중 가장 많은 것이다.

    같은 수면 먼저 나온 회사다. 둘 다 없으면 default(설정 `PREDICTION_*`)를 쓴다. 모르는 회사 이름은 세지 않는다.
    """
    review = payload.get("review") or {}
    for names in ([c.get("company") for c in review.get("claims") or [] if isinstance(c, dict)],
                  [d.get("company") for d in payload.get("allowed_documents") or [] if isinstance(d, dict)]):
        votes = Counter(k for k in map(_company_key, names) if k)
        if votes:
            return COMPANY_TARGETS[votes.most_common(1)[0][0]]
    return default


# 가정에 쓸 수 있는 태그(재무 격자 계정이 있는 것만). opex·labor·comm은 16계정에 없어 가정을 만들 수 없다
TAG_ACCOUNT = {"rev": "revenue", "opi": "op_income", "ni": "net_income", "da": "depreciation", "capex": "capex"}
DEFAULT_ASSUMPTION_TAGS = ("rev", "opi", "da")
# 주장 근거의 출처 → 모델 문장 종류. 공시 표는 재무 격자에 이미 있고, 사내 자료는 모델 학습에 없던 종류라 넣지 않는다
EVIDENCE_SOURCE_TYPE: dict[str, SourceType] = {"IR": "IR", "뉴스": "NEWS", "AR": "REPORT_OTHER"}
# 지금 공급원이 없어 늘 빠지는 입력(agent-pipeline.md 4.5)
MISSING_INPUTS = ["주가", "직전 리포트", "잠정실적"]
NO_TEXT_MESSAGE = "기준 시점 이전 IR·뉴스 문장이 없어 질문을 만들 수 없습니다."


def load_predictor(client: ModelServerClient | None = None) -> tuple[str, Predict]:
    """예측모델 Jupeter-v1.1은 모델 서빙이 올려 둔다. (백엔드 이름, 예측 함수)."""
    return "jupeter-v1.1", (client or ModelServerClient.from_env()).predict


_DOC_CITE_RE = re.compile(r"^\[doc:([^\]#]+)(?:#[^\]]*)?\]$")


@dataclass(frozen=True)
class ReviewCite:
    text: str
    published_date: date


def published_on(value: Any, as_of: date) -> date | None:
    """근거 항목 하나의 발행일. 없거나 읽을 수 없거나 기준 시점 뒤면 None(당일은 허용)."""
    try:
        d = date.fromisoformat(value) if isinstance(value, str) else value
    except ValueError:
        return None
    return d if isinstance(d, date) and d <= as_of else None


def in_doc_scope(cite: str | None, allowed_ids: frozenset[str] | None) -> bool:
    """문서 cite(`doc:`)는 허용 문서 안일 때만 통과. 표 셀 등 문서가 아닌 cite는 여기서 보지 않는다.

    대괄호가 있든 없든 같은 규칙을 쓴다. 허용 목록이 비었으면 어떤 문서도 통과하지 않는다(전체 문서로 되돌리지 않음).
    """
    inner = (cite or "").strip().removeprefix("[").removesuffix("]")
    return not inner.startswith("doc:") or allowed_doc_cite(f"[{inner}]", allowed_ids)


def review_cites(
    review: dict[str, Any], as_of: date, allowed_ids: frozenset[str] | None
) -> tuple[dict[str, ReviewCite], list[dict[str, Any]], int, int]:
    """검토 결과를 근거 항목마다 발행일과 허용 문서 범위로 거른다(agent-prediction.md 3.8).

    같은 cite를 여러 항목이 써도 항목마다 따로 본다. 통과한 항목만 남긴 주장 목록(모델·LLM 입력용)과
    cite → 내용·발행일(인용 가능 목록용)을 함께 돌려준다. 주장 본문은 그대로 둔다.
    반환: (cite → 내용·발행일, 거른 주장, 발행일로 뺀 수, 허용 문서 밖이라 뺀 수)
    """
    dropped = outside = 0

    def keep(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        nonlocal dropped, outside
        dated = [x for x in items if published_on(x.get("publishedDate"), as_of)]
        ok = [x for x in dated if in_doc_scope(x.get("cite"), allowed_ids)]
        dropped += sum(1 for x in items if x.get("cite")) - sum(1 for x in dated if x.get("cite"))
        outside += len(dated) - len(ok)
        return ok

    claims = [{**c, "evidence": keep(c.get("evidence", []))} for c in review.get("claims", [])]
    facts = [f for i in review.get("insights", []) for f in keep(i.get("facts", []))]
    out: dict[str, ReviewCite] = {}
    items = [(e.get("cite"), e.get("label"), e["publishedDate"]) for c in claims for e in c["evidence"]]
    items += [(f.get("cite"), f.get("text"), f["publishedDate"]) for f in facts]
    items += estimate_items(review.get("claims", []), as_of, allowed_ids)
    for cite, text, published in items:
        if not cite:
            continue
        d = published_on(published, as_of)
        prev = out.get(cite)
        out[cite] = ReviewCite(f"{prev.text}\n{text or ''}" if prev else (text or ""), max(d, prev.published_date) if prev else d)
    return out, claims, dropped, outside


ESTIMATE_MARK = "(추정)"


def estimate_items(
    claims: list[dict[str, Any]], as_of: date, allowed_ids: frozenset[str] | None
) -> list[tuple[str, str, Any]]:
    """검토의 분해추정(`claims[].estimate`, #497) → 인용 가능 목록 항목 (cite, 글, 발행일).

    추정 결과는 검토 코드가 피연산자 근거로 계산한 숫자다. 그 숫자를 피연산자 cite의 글에 "(추정)"을 붙여 잇는다.
    숫자 확인이 추정 결과를 허용하되, LLM은 공시 값이 아니라 추정임을 안다. 피연산자 중 하나라도 발행일·허용 문서
    확인을 통과하지 못하면 그 추정 전체를 쓰지 않는다.
    """
    out: list[tuple[str, str, Any]] = []
    for c in claims:
        est = c.get("estimate") if isinstance(c, dict) else None
        if not isinstance(est, dict) or not est.get("text"):
            continue
        operands = [o for o in est.get("operands") or [] if isinstance(o, dict)]
        if not operands or not all(o.get("cite") and published_on(o.get("publishedDate"), as_of)
                                   and in_doc_scope(o.get("cite"), allowed_ids) for o in operands):
            continue
        for o in operands:
            out.append((o["cite"], f"{ESTIMATE_MARK} {est['text']}", o["publishedDate"]))
    return out


def allowed_doc_cite(cite: str, allowed_ids: frozenset[str] | None) -> bool:
    m = _DOC_CITE_RE.match(cite)
    return bool(m and allowed_ids is not None and m.group(1) in allowed_ids)


def bn(value_won: float) -> float:
    """원 → 십억원(소수 첫째 자리)."""
    return round(value_won / 1e9, 1)


# ---------- ① 입력 조립


def select_chunks(model_chunks: list[dict[str, Any]], as_of: date, limit: int = MAX_CHUNKS) -> list[dict[str, Any]]:
    """상한을 넘는 문장 중 최근 것부터 limit개. 학습 때 규칙(jupeter_v1/dataset.py)과 같다."""
    def age(c: dict[str, Any]) -> int:
        days = (as_of - c["published_date"]).days
        return days + REPORT_OTHER_PENALTY_DAYS if c["source_type"] == "REPORT_OTHER" else days

    return sorted(model_chunks, key=age)[:limit]


@dataclass
class FinGrid:
    picked: dict[tuple[str, str], FinRow]  # (계정, 분기) → 격자에 넣은 수치
    periods: list[str]  # 오래된 분기부터, 최대 MAX_QUARTERS개
    fin_grid: dict[str, list[float | None]]  # 16계정 고정 키, 분기마다 값(없으면 None)
    warnings: list[str]


def build_fin_grid(rows: list[FinRow], as_of: date, empty_message: str = "기준 시점 이전 재무 수치가 없어 질문을 만들 수 없습니다.") -> FinGrid:
    """대상 회사 재무 수치 → 최근 12분기 격자. 기준 시점 이후 공시 칸은 빼고, 같은 칸의 정정공시는 기준 시점 이전 것 중 마지막이다.
    격자에 넣을 분기가 하나도 없으면 empty_message로 실패한다."""
    picked: dict[tuple[str, str], FinRow] = {}
    late = 0
    for r in rows:
        if r.published_date > as_of:
            late += 1
            continue
        key = (r.account, r.period)
        # 같은 칸에 정정공시가 있으면 기준 시점 이전 것 중 마지막
        if r.account in FIN_ACCOUNTS and (key not in picked or r.published_date >= picked[key].published_date):
            picked[key] = r
    warnings = [f"기준 시점 이후 공시된 재무 수치 {late}칸을 뺐습니다"] if late else []
    periods = sorted({p for _, p in picked})[-MAX_QUARTERS:]
    if not periods:
        raise PipelineError(empty_message)
    picked = {k: v for k, v in picked.items() if k[1] in periods}
    fin_grid = {a: [picked[(a, p)].value if (a, p) in picked else None for p in periods] for a in FIN_ACCOUNTS}
    return FinGrid(picked, periods, fin_grid, warnings)


@dataclass
class Assembled:
    inp: PredictionInput
    chunks: dict[str, dict[str, Any]]  # chunk_id → {cite, text}
    rows: dict[tuple[str, str], FinRow]  # (계정, 분기) → 격자에 넣은 수치
    warnings: list[str]
    dropped_docs: int = 0
    bypassed: bool = False  # 문장이 우회 기준을 넘어 예측모델을 거치지 않는다. chunks는 LLM 상한까지 남긴 것이다
    candidates: int = 0  # 자르기 전 후보 문장 수
    # 모델에 넣지 않고 인용 가능 목록에만 넣는 조각(공시 본문·주석): cite → 글. 줄을 바꿔 잇는다(#497)
    cite_only: dict[str, str] | None = None


def assemble(
    ctx: JobContext,
    claims: list[dict[str, Any]],
    reviewed: dict[str, ReviewCite],
    rows: list[FinRow],
    docs: list[DocChunk],
    target: Target,
    bypass_max_chunks: int = BYPASS_MAX_CHUNKS,
) -> Assembled:
    as_of = ctx.as_of_date
    if as_of is None:
        raise PipelineError("기준 시점이 없어 질문을 만들 수 없습니다.")
    warnings: list[str] = []

    grid = build_fin_grid(rows, as_of)
    picked, periods, fin_grid = grid.picked, grid.periods, grid.fin_grid
    warnings.extend(grid.warnings)

    # 주장 근거는 검토 결과에서 발행일을 확인한 것만, 문서 조각은 허용 문서의 doc: cite만 넣는다(agent-prediction.md 3.8)
    candidates = [
        # claims는 항목마다 발행일을 확인한 것(review_cites). 같은 cite라도 그 항목의 발행일을 쓴다
        DocChunk(cite=e["cite"], source_type=EVIDENCE_SOURCE_TYPE[e["source"]],
                 published_date=e["publishedDate"], text=e["label"])
        for c in claims
        for e in c.get("evidence", [])
        if e.get("source") in EVIDENCE_SOURCE_TYPE and e.get("cite") in reviewed and e.get("label")
    ]
    outside = [d for d in docs if not allowed_doc_cite(d.cite, ctx.allowed_document_version_ids)]
    if outside:
        warnings.append(f"허용 문서 밖의 문서 조각 {len(outside)}개를 뺐습니다")
    in_scope = [d for d in docs if allowed_doc_cite(d.cite, ctx.allowed_document_version_ids)]
    candidates += [d for d in in_scope if d.source_type != CITE_ONLY]
    # 공시 본문·주석은 모델 학습에 없던 입력이라 모델에 넣지 않고, 기준 시점을 지난 것만 인용 가능 목록에 넣는다
    cite_only: dict[str, str] = {}
    seen_cite_only: set[tuple[str, str]] = set()
    for d in in_scope:
        text = d.cite_text or " ".join([d.text, *(d.values or [])])
        if d.source_type != CITE_ONLY or d.published_date > as_of or (d.cite, text) in seen_cite_only:
            continue
        if len(seen_cite_only) >= MAX_CITE_ONLY:
            break
        seen_cite_only.add((d.cite, text))
        cite_only[d.cite] = f"{cite_only[d.cite]}\n{text}" if d.cite in cite_only else text
    chunks: dict[str, dict[str, Any]] = {}
    seen: set[tuple[str, str, tuple[str, ...]]] = set()
    model_chunks = []
    for d in candidates:
        # 표 행은 항목명이 같아도(3Q24 등) 값이 다르면 다른 문장이다. IR 문서는 cite가 문서마다 하나다
        key = (d.cite, d.text, tuple(d.values or ()))
        if d.published_date > as_of or key in seen:
            continue
        seen.add(key)
        cid = f"c_{len(model_chunks) + 1:03d}"
        # LLM·인용 가능 목록에는 표 행의 값까지 붙여 넘긴다. 항목명만 가면 값을 쓸 수도, 숫자 확인을 통과할 수도 없다
        chunks[cid] = {"cite": d.cite, "text": d.cite_text or " ".join([d.text, *(d.values or [])])}
        model_chunks.append({"chunk_id": cid, "source_type": d.source_type, "published_date": d.published_date,
                             "text": d.text, "values": d.values})
    # 최소 입력은 표(재무 격자) 하나와 글 하나다(모델 담당 합의). 글이 없으면 실패시키고 다른 자료로 채우지 않는다
    if not model_chunks:
        raise PipelineError(NO_TEXT_MESSAGE)
    candidates = len(model_chunks)
    bypassed = candidates > bypass_max_chunks
    # 우회하면 LLM 상한, 아니면 모델 학습 상한까지만 남긴다
    limit = LLM_MAX_CHUNKS if bypassed else MAX_CHUNKS
    if bypassed:
        warnings.append(f"근거 문장 {len(model_chunks)}개가 기준 {bypass_max_chunks}개를 넘어 예측모델을 거치지 않고 질문을 만들었습니다")
    if len(model_chunks) > limit:
        warnings.append(f"문장 {len(model_chunks)}개 중 {limit}개만 {'LLM' if bypassed else '모델'}에 들어갑니다")
        model_chunks = select_chunks(model_chunks, as_of, limit)
        chunks = {c["chunk_id"]: chunks[c["chunk_id"]] for c in model_chunks}

    inp = PredictionInput.model_validate({
        "stock_code": target.stock_code,
        "stock_name": target.stock_name,
        "as_of_date": as_of,
        "induty_code": target.induty_code,
        "input_1_dashboard": {"quarters": periods, "is_ytd": [True] * len(periods), "fin_grid": fin_grid},
        "input_2_chunks": model_chunks,
        # 기준 시점이 분기 말일이라 그 분기 실적이 아직 없다(agent-pipeline.md 4.2 (가))
        "lever": {"mode": "EARN_PREVIEW"},
    })
    return Assembled(inp, chunks, picked, warnings, len(outside), bypassed, candidates, cite_only)


# ---------- ③ 가정


def build_assumptions(
    rows: dict[tuple[str, str], FinRow], tags: tuple[str, ...], reviewed: dict[str, ReviewCite]
) -> tuple[list[dict[str, Any]], list[str]]:
    """태그마다 그 계정의 가장 최근 분기 공시값. LLM을 거치지 않는다.

    그 칸의 cite가 검토 결과에 있을 때만 만든다. 캔버스에 없는 칸은 research가 범위(C10)에서 빼기 때문이다(agent-prediction.md 3.8).
    """
    out, warnings = [], []
    for tag in tags:
        account = TAG_ACCOUNT.get(tag)
        found = sorted((r for (a, _), r in rows.items() if a == account), key=lambda r: r.period)
        if not found:
            warnings.append(f"가정 '{tag}'에 쓸 재무 수치가 없습니다")
            continue
        r = found[-1]
        if r.cite not in reviewed:
            warnings.append(f"가정 '{tag}'의 근거 칸이 검토 결과에 없어 만들지 않았습니다")
            continue
        out.append({"tag": tag, "name": ACCOUNT_NAMES[r.account], "value": bn(r.value), "cite": r.cite,
                    "period": r.period, "publishedDate": reviewed[r.cite].published_date.isoformat()})
    return out, warnings


# ---------- ⑥ 확인

# 기간·날짜 표기(2025년, 2025Q4, 4Q25, 3분기, 2026-03-18)는 숫자 검사에서 뺀다
_PERIOD_RE = re.compile(r"\d{4}-\d{2}-\d{2}|\d{4}\s*년|\d{4}Q[1-4]|[1-4]Q\d{2}|[1-4]\s*분기|\d{2}\s*년")
# 부호·통화 기호·값. 부호는 통화 기호 앞뒤 어디에 와도 읽는다(-$5, $-5)
_NUM_RE = re.compile(r"([+\-−△])?\s*([$₩€£¥])?\s*([+\-−△])?\s*(\d+(?:,\d{3})*(?:\.\d+)?)")
# 가로 공백(탭·NBSP·전각 공백 포함)은 한 칸으로 줄여서 읽는다. "590.7  달러"도 "590.7 달러"와 같다
_HSPACE_RE = re.compile(r"[ \t\u00a0\u2000-\u200b\u3000]+")
# 숫자 뒤 낱말 하나(붙어 있거나 한 칸 띄움). 기호 단위를 한글·영문보다 먼저 본다
_UNIT_TOKEN_RE = re.compile(r" ?(%p|%|[$₩€£¥]|[A-Za-z]+|[가-힣]+)")
# 아는 한글 단위. 긴 단위를 먼저 둔다(십억원이 억원·원보다 앞)
_KNOWN_KR_UNITS = ("십억원", "백만원", "천원", "만원", "억원", "조원", "배", "원", "조", "억")
# 단위 뒤에 와도 단위의 일부가 아닌 조사·방향어의 첫 글자와, 띄어 쓴 수량 표현
_NOT_UNIT = set("로으이가은는을를의에와과도만까부씩증감상하늘줄확축성악")
_NOT_UNIT_WORDS = ("정도", "수준", "이상", "이하", "미만", "초과", "내외", "가량", "안팎", "전후", "규모", "대비", "기준", "및", "또는")
# 증감 표현. 역성장을 성장보다 먼저 본다
_DIR_RE = re.compile(r"(역성장|감소|하락|줄|축소|악화|감익)|(증가|상승|늘|확대|개선|성장|증익)")
# 숫자 뒤(다음 숫자·문장부호 전, 12자). 대조 연결어(지만·으나·반면·는데·에도·면서) 앞까지만 같은 절로 본다
_DIR_AFTER_RE = re.compile(r"[^\d,.;·)\n]{0,12}")
_AFTER_CUT_RE = re.compile(r"지만|으나|반면|는데|에도|면서")
# 숫자 앞은 같은 절만 본다. 문장부호와 대조 연결어(에도·지만·으나·는데·면서) 뒤부터, 20자
_CLAUSE_CUT_RE = re.compile(r"[\d,.;·(\n]|에도|지만|으나|는데|면서")
# 숫자 뒤 기간을 찾을 때 넘지 않는 곳. 괄호 안 기간(2,400억원(4Q24))은 같은 숫자의 기간이다
_PERIOD_AFTER_CUT_RE = re.compile(r"[\d,.;·\n]|에도|지만|으나|는데|면서|반면")
_NEG = {"-", "−", "△"}
CONFLICT = "!"  # 명시 부호와 바로 뒤 증감 표현이 반대(-12.9% 증가). 어떤 근거와도 맞지 않는다

# 숫자 바로 앞 기간(연도, 분기). 모르는 칸은 None
Period = tuple[int | None, int | None] | None
# (방향 +/-/!, 값, 단위, 방향이 명시 부호인지, 기간). 글에 없으면 None
Num = tuple[str | None, float, str | None, bool, Period]
# 기간 표기와 숫자 사이 최대 글자 수("4Q25 영업이익 2,400억원")
_PERIOD_SPAN = 20
_PERIOD_MARK = "\x00"


def _period_key(token: str) -> Period:
    """기간 표기 → (연도, 분기). 날짜(2026-03-18)는 기간으로 보지 않는다."""
    t = token.replace(" ", "")
    if m := re.fullmatch(r"(\d{4})Q([1-4])", t):
        return int(m[1]), int(m[2])
    if m := re.fullmatch(r"([1-4])Q(\d{2})", t):
        return 2000 + int(m[2]), int(m[1])
    if m := re.fullmatch(r"(\d{2}|\d{4})년", t):
        return (int(m[1]) if len(m[1]) == 4 else 2000 + int(m[1])), None
    if m := re.fullmatch(r"([1-4])분기", t):
        return None, int(m[1])
    return None


def _mark_periods(text: str) -> tuple[str, list[tuple[int, Period]]]:
    """기간 표기를 한 칸으로 지우고(예전과 같은 글), 지운 자리와 기간을 돌려준다.

    붙어 있는 연도·분기(2025년 4분기)는 하나로 합친다.
    """
    keys = [_period_key(m.group()) for m in _PERIOD_RE.finditer(text)]
    marked = re.sub(f" ?{_PERIOD_MARK} ?", _PERIOD_MARK, _HSPACE_RE.sub(" ", _PERIOD_RE.sub(_PERIOD_MARK, text)))
    spots: list[tuple[int, Period]] = []
    for pos, key in zip((i for i, ch in enumerate(marked) if ch == _PERIOD_MARK), keys):
        if spots and spots[-1][0] >= pos - 2 and spots[-1][1] and key:
            prev = spots.pop()[1]
            key = (key[0] or prev[0], key[1] or prev[1])
        spots.append((pos, key))
    return marked.replace(_PERIOD_MARK, " "), spots


def _same_period(p: Period, ap: Period) -> bool:
    """글과 근거 모두 기간을 적었으면 연도·분기 중 양쪽에 있는 칸이 같아야 한다."""
    if p is None or ap is None:
        return True
    return all(a is None or b is None or a == b for a, b in zip(p, ap))


def _unit(rest: str) -> tuple[str | None, int]:
    """숫자 바로 뒤의 단위와 그 길이. 아는 단위는 낱말 전체가 그 단위(+조사)일 때만 인정한다(5배럴은 배가 아니다).

    모르는 단위는 조사 앞까지 낱말 전체로 비교한다(달러로 → 달러, 배럴 → 배럴).
    """
    if not (t := _UNIT_TOKEN_RE.match(rest)):
        return None, 0
    word = t.group(1)
    if not ("가" <= word[0] <= "힣"):
        return word, t.end()
    for k in _KNOWN_KR_UNITS:
        if word.startswith(k) and (len(word) == len(k) or word[len(k)] in _NOT_UNIT):
            return k, t.start(1) + len(k)
    if word[0] in _NOT_UNIT or word.startswith(_NOT_UNIT_WORDS):
        return None, 0
    n = next((i for i, ch in enumerate(word) if i and ch in _NOT_UNIT), len(word))
    return word[:n], t.start(1) + n


def _word_direction(span: str, last: bool = False) -> str | None:
    found = list(_DIR_RE.finditer(span))
    if not found:
        return None
    d = found[-1] if last else found[0]
    return "-" if d.group(1) else "+"


def numbers(text: str) -> set[Num]:
    """숫자마다 방향과 단위(앞의 통화 기호, 뒤의 단위)를 함께 뽑는다.

    방향: 명시 부호가 먼저다. 바로 뒤 증감 표현이 부호와 반대면 CONFLICT다.
    부호가 없으면 숫자 뒤 증감 표현, 없으면 같은 절 안 숫자 앞의 증감 표현(증가해 12.9%)을 쓴다.
    기간: 숫자 바로 앞(20자 안, 사이에 다른 숫자 없음)의 기간 표기(4Q25, 2025Q4, 2025년 4분기).
    앞에 없으면 같은 절 안 숫자 뒤(20자 안, 쉼표·마침표·대조 연결어를 넘지 않음)의 기간
    ("2,400억원을 기록한 4Q25").
    """
    text, spots = _mark_periods(text)
    out: set[Num] = set()
    matches = list(_NUM_RE.finditer(text))
    for i, m in enumerate(matches):
        prev_end = matches[i - 1].end() if i else 0
        # 매치는 숫자 앞 공백부터 잡힐 수 있어 숫자 자체(그룹 4)의 시작으로 본다
        period = next((k for pos, k in reversed(spots)
                       if prev_end <= pos < m.start(4) and m.start(4) - pos <= _PERIOD_SPAN), None)
        if period is None:
            period = next((k for pos, k in spots
                           if m.end() <= pos and pos - m.end() <= _PERIOD_SPAN
                           and not _PERIOD_AFTER_CUT_RE.search(text[m.end():pos])), None)
        sign1, currency, sign2, value = m.groups()
        sign = sign1 or sign2
        rest = text[m.end():]
        unit, used = _unit(rest)
        unit = currency or unit
        after = _word_direction(_AFTER_CUT_RE.split(_DIR_AFTER_RE.match(rest[used:]).group(), 1)[0])
        direction = "-" if sign in _NEG else "+" if sign == "+" else None
        explicit = direction is not None
        if explicit and after and after != direction:
            direction = CONFLICT
        elif direction is None:
            before = text[: m.start()]
            cut = max((c.end() for c in _CLAUSE_CUT_RE.finditer(before)), default=0)
            direction = after or _word_direction(before[cut:][-20:], last=True)
        out.add((direction, float(value.replace(",", "")), unit, explicit, period))
    return out


def _same_direction(d: str | None, explicit: bool, ad: str | None) -> bool:
    """글의 방향 d가 근거 방향 ad와 맞는지. 근거에 방향이 없으면 양수로 보되, 증감 표현은 막지 않는다."""
    if d is None:
        return True
    if d == CONFLICT:
        return False
    if ad is not None:
        return d == ad
    return not (explicit and d == "-")  # 부호 없는 양수 근거에 명시적 음수는 다른 값이다


def unsupported(text: str, allowed: set[Num]) -> bool:
    """근거에 없는 숫자가 있는지. 모든 글(질문 topic·q·why, 리포트 제목·요지·절)이 이 검사를 쓴다.

    값이 같아야 한다. 글과 근거 모두 방향이 있으면 같아야 하고(-12.9% ↔ 12.9% 감소·감소해 12.9%는 같음,
    12.9% 증가·증가해 12.9%는 다름), 부호와 증감 표현이 서로 반대인 글(-12.9% 증가)은 늘 걸린다.
    부호 없는 근거(양수)에 명시적 음수(-590.7)를 쓰면 다르다.
    글과 근거 모두 숫자 앞에 기간을 적었으면 같아야 한다(근거 "4Q24 2,400억원"으로 "4Q25 2,400억원"을 쓸 수 없다).
    글에 단위를 쓰면 근거의 단위 전체와 같아야 한다(모르는 단위·띄어 쓴 단위·앞에 붙은 통화 기호도 단위로 본다).
    ponytail: 단위 환산은 하지 않는다(590.7십억원 ≠ 5,907억원). 근거와 같은 단위로 쓰게 프롬프트가 지시한다.
    """
    return any(
        not any(v == av and (u is None or u == au) and _same_direction(d, ex, ad) and _same_period(p, ap)
                for ad, av, au, _, ap in allowed)
        for d, v, u, ex, p in numbers(text)
    )


_NOT_A_VALUE_RE = re.compile(
    r"(?<![\d.,A-Za-z])(?:"
    r"[3-6]G(?![A-Za-z])"
    r"|(?:[2-9]\s?개?사|\d{1,2}\s?위)(?=$|[^가-힣]|의|가|는|은|를|와|과|도|간|에|로|중|권)"
    r")"
)
_HALF_FISCAL_RE = re.compile(r"(?<![A-Za-z\d])(?:FY|[12]H)\s?(\d{4}|\d{2})(?!\d)")


_GLUED_AFTER_UNIT_RE = re.compile(r"(?<=\d)(\s?(?:십억원|백만원|천원|만원|억원|조원|원|%p|%|배))(?=보다|보단|대비|였|인|입|임|처럼|만큼)")
_BASE_PERIOD_RE = re.compile(r"(?:\d{4}Q[1-4]|[1-4]Q\d{2}|(?:\d{4}|\d{2})\s*년(?:\s*[1-4]\s*분기)?|[1-4]\s*분기)(?=\s*(?:보다|대비))")


_NEXT_VALUE_PERIOD_RE = re.compile(r"(?<=으로)\s+(?=(?:\d{4}Q[1-4]|[1-4]Q\d{2}|(?:\d{4}|\d{2})\s*년(?:\s*[1-4]\s*분기)?)\s*\d)")


_ARROW_UNIT_RE = re.compile(r"(\d)(\s*→\s*(?:[1-4]Q\d{2}\s+)?[+\-−△]?\d[\d,]*(?:\.\d+)?\s?(십억원|백만원|천원|만원|억원|조원|원|%p|%|배))")


def _normalize(text: str) -> str:
    """예상 질문 검사에서만 쓴다. 수치가 아닌 표현과 비교 기준 기간(2024년보다)을 지우고,
    FY26·1H25는 연도로 바꾸고, 단위에 붙은 말(원보다)은 띄우고, 뒤 숫자의 기간 앞은 끊고,
    `7.8 → 141.4십억원`의 앞 값에도 단위를 붙인다."""
    text = _HALF_FISCAL_RE.sub(lambda m: f"{2000 + int(m[1]) % 100}년", text)
    text = _GLUED_AFTER_UNIT_RE.sub(r"\1 ", _BASE_PERIOD_RE.sub("", text))
    text = _NEXT_VALUE_PERIOD_RE.sub(", ", text)
    text = _ARROW_UNIT_RE.sub(r"\1\3\2", text)
    return _NOT_A_VALUE_RE.sub(" ", text)


def _numbers(text: str) -> set[Num]:
    return numbers(_normalize(text))


def _unsupported(text: str, allowed: set[Num]) -> bool:
    return unsupported(_normalize(text), allowed)


def check_questions(questions: list[Question], citable: dict[str, str]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """인용할 수 없는 cite를 빼고, 근거에 없는 숫자가 든 글을 비운다. 근거를 모두 잃은 질문은 뺀다."""
    kept, dropped_cites, blanked, dropped_questions = [], 0, [], 0
    for i, q in enumerate(questions):
        cites = [c for c in dict.fromkeys(q.cite) if c in citable]
        dropped_cites += len(q.cite) - len(cites)
        if not cites:
            dropped_questions += 1
            continue
        allowed = set().union(*(_numbers(citable[c]) for c in cites))
        if _unsupported(q.q, allowed):
            blanked.append(f"questions[{i}].q")
            dropped_questions += 1
            continue
        topic, why = q.topic, q.why
        if _unsupported(topic, allowed):
            blanked.append(f"questions[{i}].topic")
            topic = ""
        if _unsupported(why, allowed):
            blanked.append(f"questions[{i}].why")
            why = ""
        kept.append({"topic": topic, "tags": q.tags, "q": q.q, "why": why, "level": q.level, "cite": cites})
    kept.sort(key=lambda q: q["level"] != "높음")
    return kept, {"droppedCites": dropped_cites, "blankedTexts": blanked, "droppedQuestions": dropped_questions}


def check_report(report: Report, citable: dict[str, str]) -> tuple[dict[str, Any], list[str], int]:
    """리포트도 질문과 같은 규칙으로 확인한다. 절의 숫자는 그 절이 인용한 근거에, 제목·요지의 숫자는 인용 가능한 근거 어디에든 있어야 한다.

    규칙을 어긴 제목·요지는 비우고, 근거를 잃었거나 근거에 없는 숫자를 쓴 절은 뺀다. 고쳐 쓰지 않는다.
    """
    blanked: list[str] = []
    dropped_cites = 0
    every = set().union(*(_numbers(t) for t in citable.values()))
    title, summary = report.title, report.summary
    if _unsupported(title, every):
        blanked.append("report.title")
        title = ""
    if _unsupported(summary, every):
        blanked.append("report.summary")
        summary = ""
    sections = []
    for i, sec in enumerate(report.sections):
        cites = [c for c in dict.fromkeys(sec.cite) if c in citable]
        dropped_cites += len(sec.cite) - len(cites)
        allowed = set().union(*(_numbers(citable[c]) for c in cites)) if cites else set()
        if not cites or _unsupported(sec.heading, allowed) or _unsupported(sec.body, allowed):
            blanked.append(f"report.sections[{i}]")
            continue
        sections.append({"heading": sec.heading, "body": sec.body, "cite": cites})
    return {"title": title, "summary": summary, "sections": sections}, blanked, dropped_cites


def _question_ok(q: Question, citable: dict[str, str]) -> bool:
    _, checks = check_questions([q], citable)
    return not checks["droppedQuestions"] and not checks["blankedTexts"]


def _section_ok(report: Report, section: Any, citable: dict[str, str]) -> bool:
    checked, _, _ = check_report(report.model_copy(update={"sections": [section]}), citable)
    return bool(checked["sections"])


def repair_draft(context: dict[str, Any], draft: QuestionDraft, citable: dict[str, str], llm: LLM) -> QuestionDraft:
    """검사에 걸린 항목만 한 번 다시 쓰게 해, 통과한 것만 바꿔 넣는다. 실패하면 원래 초안을 돌려준다."""
    report = draft.report
    bad_questions = [i for i, q in enumerate(draft.questions) if not _question_ok(q, citable)]
    bad_sections = [i for i, s in enumerate(report.sections) if not _section_ok(report, s, citable)]
    _, blanked, _ = check_report(report, citable)
    bad_heads = [name for name in ("title", "summary") if f"report.{name}" in blanked]
    if not (bad_questions or bad_sections or bad_heads):
        return draft

    no_cite = sum(not any(c in citable for c in draft.questions[i].cite) for i in bad_questions)
    log.info("예상 질문 검사에 걸림: 질문 %d(근거 없음 %d, 숫자 %d), 절 %d, 제목·요지 %d",
             len(bad_questions), no_cite, len(bad_questions) - no_cite, len(bad_sections), len(bad_heads))
    failed = {
        "questions": [draft.questions[i].model_dump() for i in bad_questions],
        "sections": [report.sections[i].model_dump() for i in bad_sections],
        **{name: getattr(report, name) for name in bad_heads},
    }
    try:
        new = rewrite_failed(context, draft, failed, llm)
    except Exception as e:
        log.warning("예상 질문 다시 쓰기 실패: %s", type(e).__name__)
        return draft

    questions, sections = list(draft.questions), list(report.sections)
    fixed = 0
    if len(new.questions) == len(bad_questions):
        for i, q in zip(bad_questions, new.questions):
            if _question_ok(q, citable):
                questions[i], fixed = q, fixed + 1
    if len(new.sections) == len(bad_sections):
        for i, s in zip(bad_sections, new.sections):
            if _section_ok(report, s, citable):
                sections[i], fixed = s, fixed + 1
    every = set().union(*(_numbers(t) for t in citable.values()))
    heads = {n: v for n in bad_heads if (v := getattr(new, n)) and not _unsupported(v, every)}
    log.info("예상 질문 다시 쓰기로 살린 항목: %d/%d", fixed + len(heads),
             len(bad_questions) + len(bad_sections) + len(bad_heads))
    return draft.model_copy(update={
        "questions": questions,
        "report": report.model_copy(update={"sections": sections, **heads}),
    })


# ---------- 전체


def run_prediction(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    predict: Predict,
    backend: str,
    llm: LLM,
    fin_source: FinSource,
    doc_source: DocSource,
    target: Target | None = None,
    assumption_tags: tuple[str, ...] = DEFAULT_ASSUMPTION_TAGS,
    bypass_max_chunks: int = BYPASS_MAX_CHUNKS,
) -> dict[str, Any]:
    target = target or Target.from_env()
    if ctx.as_of_date is None:
        raise PipelineError("기준 시점이 없어 질문을 만들 수 없습니다.")
    review = payload["review"]
    data_version = payload.get("data_version")
    # 이후 모든 단계(모델 입력, LLM 입력, 인용 가능 목록)는 발행일을 통과한 근거 항목만 쓴다
    reviewed, claims, dropped_review, outside_review = review_cites(review, ctx.as_of_date, ctx.allowed_document_version_ids)

    rows, fin_warnings = _unpack(fin_source(ctx, data_version))
    docs, doc_warnings = _unpack(doc_source(ctx, payload.get("allowed_documents", []), claims))
    a = assemble(ctx, claims, reviewed, rows, docs, target, bypass_max_chunks)
    a.warnings.extend(fin_warnings + doc_warnings)
    if dropped_review:
        a.warnings.append(f"발행일이 없거나 기준 시점 뒤인 검토 근거 {dropped_review}개를 뺐습니다")
    if outside_review:
        a.warnings.append(f"허용 문서 밖의 검토 근거 {outside_review}개를 뺐습니다")

    if a.bypassed:
        signals = bypass_report(backend, MISSING_INPUTS, a.candidates, bypass_max_chunks)
    else:
        try:
            out = predict(a.inp)
        except PipelineError:
            raise
        except Exception:
            log.exception("예측모델 실행 실패")
            raise PipelineError("예측 모델을 실행하지 못했습니다.") from None
        # 재무 칸은 검토 결과에 같은 cite가 있을 때만 근거가 된다(agent-prediction.md 3.8)
        cell_cites = {k: r.cite for k, r in a.rows.items() if r.cite in reviewed}
        signals = build_report(out, a.chunks, cell_cites, backend, MISSING_INPUTS)
    assumptions, assume_warnings = build_assumptions(a.rows, assumption_tags, reviewed)

    # 인용할 수 있는 근거: 검토 결과의 cite + 모델에 넣은 허용 문서 조각. 모두 발행일이 기준 시점 이하다.
    # 같은 cite의 근거끼리는 줄을 바꿔 잇는다. 숫자 확인이 앞 근거의 숫자에 뒤 근거의 기간을 붙이지 않게 한다
    citable = {cite: rc.text for cite, rc in reviewed.items()}
    for x in assumptions:
        citable[x["cite"]] += f"\n{x['name']} {x['period']} {x['value']}십억원"
    # 검토에 이미 있는 cite라도 모델에 넣은 문서 조각의 본문을 합친다(신호가 그 본문의 숫자를 가리킬 수 있다).
    # 검토 근거 문장과 완전히 같은 조각만 건너뛴다. 부분 문자열로 비교하면 180% 안의 80%가 빠진다
    labels = {(e.get("cite"), e.get("label")) for c in claims for e in c["evidence"]}
    for ch in a.chunks.values():
        if (ch["cite"], ch["text"]) not in labels:
            citable[ch["cite"]] = f"{citable.get(ch['cite'], '')}\n{ch['text']}".strip()
    # 공시 본문·주석 조각(모델 입력 아님)도 인용할 수 있다(#497). 허용 문서·기준 시점은 assemble이 확인했다
    for cite, text in (a.cite_only or {}).items():
        citable[cite] = f"{citable.get(cite, '')}\n{text}".strip()

    context = {
        "claims": [{"id": c.get("id"), "text": c.get("text"), "tags": c.get("tags", []),
                    # 발행일 검사(review_cites)를 항목마다 통과한 근거만 보인다. 미래 자료의 문장이 섞이지 않게
                    "evidence": [{"cite": e.get("cite"), "label": e.get("label")} for e in c["evidence"]]}
                   for c in claims],
        "signals": llm_view(signals),
        "assumptions": [{k: x[k] for k in ("tag", "name", "value", "period", "cite")} for x in assumptions],
        "citable": [{"cite": k, "label": v} for k, v in citable.items()],
    }
    started = time.monotonic()
    draft = generate_questions(context, llm)
    if time.monotonic() - started <= REWRITE_AFTER_AT_MOST_SECONDS:
        draft = repair_draft(context, draft, citable, llm)
    questions, checks = check_questions(draft.questions, citable)
    if not questions:
        raise PipelineError("근거가 확인된 질문을 만들지 못했습니다.")
    report, report_blanked, report_dropped = check_report(draft.report, citable)
    checks["blankedTexts"] += report_blanked
    checks["droppedCites"] += report_dropped
    log.info("예상 질문에서 지운 항목: 질문 %d, 글 %d, 근거 %d",
             checks["droppedQuestions"], len(checks["blankedTexts"]), checks["droppedCites"])

    return {
        "schemaVersion": RESULT_SCHEMA_VERSION,
        "report": report,
        "questions": questions,
        "assumptions": assumptions,
        "meta": {
            "signals": signals,
            **checks,
            "droppedCites": checks["droppedCites"] + dropped_review + outside_review + a.dropped_docs,
            "dataVersionId": (data_version or {}).get("id"),
            "warnings": a.warnings + assume_warnings,
        },
    }
