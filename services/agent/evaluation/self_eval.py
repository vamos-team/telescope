"""④' 자체 평가: 애널리스트 리포트가 0건일 때 확정 공시 실적·공시/IR/뉴스 근거로 쟁점을 도출해 질문을 대조한다.

입출력 경계: docs/ai/agent-evaluation.md 4.7 (`EvaluationInput` → `IssueSection | None`).
- 평가 기간 밖 자료를 쓰지 않는다(재무 수치는 ctx.as_of_date까지, 문서 조각은 window.start ≤ published_date ≤ window.end).
- 숫자(전년 동기·직전 분기 증감률)는 코드가 계산하고, LLM 글의 숫자와 cite·ID는 코드가 확인한다.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from job_shell.jobs.pipeline import PipelineError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from evaluation.issues import LLM_FAILED
from evaluation.pipeline import (
    EvaluationInput,
    IssueSection,
    QuarterSource,
    QuarterValue,
    _cells,
    quarter_label,
)
from prediction.pipeline import Fetched, Target, _unpack, bn, numbers, unsupported
from prediction.questions import LLM
from prediction.retrieval import Call, RetrievalClient, RetrievalError
from prediction.schema import FIN_ACCOUNTS
from prediction.signals import ACCOUNT_NAMES

log = logging.getLogger(__name__)

MAX_FIN_EVIDENCE = 12
MAX_DOC_EVIDENCE = 12
MAX_DOC_QUERIES = 6
DOC_TOP_K = 6
DOC_TEXT_CHARS = 500
_QUARTER_RE = re.compile(r"^(\d{4})Q([1-4])$")
_ALLOWED_DOC_TYPES = {"DART": "공시", "PRELIM": "공시", "IR": "IR", "NEWS": "뉴스"}

SYSTEM_PROMPT = """당신은 증권사 리서치 센터의 시니어 애널리스트다. 지난 분기에 회사 재무기획 담당자가 "애널리스트가 던질 질문"을 미리 예측해 두었다.
이번 평가 기간에 발행된 애널리스트 리포트가 없어, 대신 평가 분기의 실제 확정 공시 실적 변동과 평가 기간 내 공시·IR·뉴스 근거(evidences)를 읽고 예측이 맞았는지 자체 평가한다.

입력 JSON
- quarter: 평가 분기(예: 2Q26)
- evidences: 평가 분기의 실제 실적 변동 및 평가 기간 내 공시·IR·뉴스 근거. 각 항목은 cite(근거 ID), source(출처), text(사실 내용)를 가진다.
- questions: 예측해 둔 질문. id, 쟁점명(topic), 질문(q), 이유(why)
- claims: 질문을 만들 때 캔버스에 근거가 충분했던 주장. id, 문장(text)

할 일
1. issues: evidences에서 실제로 나타난 실적 변화나 공시·IR·뉴스 사안을 바탕으로, 애널리스트가 이번 분기에 반드시 물었을 핵심 투자 쟁점을 3~8개로 묶는다. title은 리포트 소제목 같은 짧은 쟁점명, cites는 그 쟁점의 근거 cite 목록(하나 이상, 반드시 evidences의 cite 그대로).
2. matches: questions의 질문마다 하나. 판정은 질문이 실제로 묻는 것(무엇을, 어느 방향으로, 언제·왜)을 기준으로 한다.
   - 질문이 묻는 핵심이 evidences에서 도출된 쟁점과 맞닿으면 그 쟁점의 id를 issue에 단다. 표현이 달라도 같은 투자 쟁점을 같은 관점으로 다뤘으면 맞음이다.
   - 소재(예: CapEx, 감가상각비)만 같고 질문이 묻는 구체 사항(시점, 규모, 원인, 방향)이 근거에 없으면 issue는 null이다.
   - reason에 "다루지 않았다", "확인되지 않는다"처럼 질문의 핵심이 빠졌다고 쓰게 되면 그 판정은 null이다.
   reason은 판정 이유 한 문장.
3. missed: 어느 질문과도 짝이 없는 쟁점마다 하나. kind는 claims에 그 쟁점과 관련된 주장이 있었으면 "not_asked"(근거는 있었지만 질문하지 않음), 없었으면 "no_evidence"(캔버스에 관련 근거가 없었음). not_asked면 claims에 관련 주장 id를 단다. reason은 이유 한 문장.
4. summary: 평가 총평 2~3문장. 애널리스트 리포트 대신 확정 실적·공시 기준으로 평가했을 때 예측이 잘 맞은 영역과 놓친 영역, 다음 예측에서 보강할 점.

규칙
- issues의 id는 i1, i2처럼 새로 붙인다. evidences의 cite와 questions·claims의 id는 입력에 있는 것만 그대로 쓰고 만들거나 고치지 않는다.
- 숫자를 새로 만들지 않는다. 숫자를 쓰면 evidences의 text에 적힌 값과 단위를 그대로 쓴다. 정밀도·재현율·개수는 쓰지 않는다.
- "모델", "LLM", "입력" 같은 시스템 표현을 쓰지 않는다.
"""


@dataclass(frozen=True)
class SelfDocChunk:
    """평가 기간 안 공시·IR·뉴스 조각 하나."""

    cite: str
    source: str
    published_date: date
    title: str
    text: str


SelfDocSource = Callable[[EvaluationInput], "list[SelfDocChunk] | Fetched"]


class SelfIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    cites: list[str]


class SelfMatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1)
    issue: str | None
    reason: str


class SelfMissed(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issue: str = Field(min_length=1)
    kind: Literal["no_evidence", "not_asked"]
    claims: list[str]
    reason: str


class SelfIssueDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issues: list[SelfIssue] = Field(min_length=1, max_length=10)
    matches: list[SelfMatch]
    missed: list[SelfMissed]
    summary: str


def _year_ago(quarter: str) -> str | None:
    m = _QUARTER_RE.match(quarter)
    return f"{int(m.group(1)) - 1}Q{m.group(2)}" if m else None


def _prev_quarter(quarter: str) -> str | None:
    m = _QUARTER_RE.match(quarter)
    if not m:
        return None
    y, q = int(m.group(1)), int(m.group(2))
    return f"{y - 1}Q4" if q == 1 else f"{y}Q{q - 1}"


def _pct_change(cur: float, prev: float) -> float | None:
    if prev == 0:
        return None
    return round((cur - prev) / abs(prev) * 100, 1)


def _fmt_pct(pct: float) -> str:
    return f"{'+' if pct >= 0 else ''}{pct:.1f}%"


def build_financial_evidences(
    quarter: str, rows: dict[tuple[str, str], QuarterValue]
) -> list[dict[str, Any]]:
    """평가 분기 3개월 확정 실적과 전년 동기·직전 분기 비교를 코드로 계산해 근거 목록을 만든다."""
    yoy_q = _year_ago(quarter)
    qoq_q = _prev_quarter(quarter)
    q_lbl = quarter_label(quarter)
    ranked: list[tuple[float, dict[str, Any]]] = []

    for account in FIN_ACCOUNTS:
        cur = rows.get((account, quarter))
        if cur is None:
            continue
        cites = _cells(cur)
        if not cites:
            continue
        name = ACCOUNT_NAMES.get(account, account)
        cur_bn = bn(cur.value)
        parts: list[str] = []
        score = 0.0

        yoy = rows.get((account, yoy_q)) if yoy_q else None
        if yoy is not None:
            p = _pct_change(cur.value, yoy.value)
            if p is not None:
                parts.append(f"전년 동기({quarter_label(yoy_q)}) {bn(yoy.value):,.1f}십억원 대비 {_fmt_pct(p)}")
                score = max(score, abs(p))

        qoq = rows.get((account, qoq_q)) if qoq_q else None
        if qoq is not None:
            p = _pct_change(cur.value, qoq.value)
            if p is not None:
                parts.append(f"직전 분기({quarter_label(qoq_q)}) {bn(qoq.value):,.1f}십억원 대비 {_fmt_pct(p)}")
                score = max(score, abs(p))

        detail = f" ({', '.join(parts)})" if parts else ""
        text = f"{name} {q_lbl} 실적 {cur_bn:,.1f}십억원{detail}"
        ranked.append((score, {"cite": cites[0], "source": "공시 실적", "label": f"{name} {q_lbl} 실적", "text": text}))

    ranked.sort(key=lambda item: item[0], reverse=True)
    return [item for _, item in ranked[:MAX_FIN_EVIDENCE]]


def build_doc_evidences(inp: EvaluationInput, chunks: list[SelfDocChunk]) -> list[dict[str, Any]]:
    """평가 기간(window.start ≤ 발행일 ≤ window.end) 안의 문서 조각만 남긴다."""
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for ch in chunks:
        if not (inp.window.start <= ch.published_date <= inp.window.end):
            continue
        text = " ".join((ch.text or "").split())[:DOC_TEXT_CHARS]
        if not ch.cite or not text or (ch.cite, text) in seen:
            continue
        seen.add((ch.cite, text))
        title = " ".join((ch.title or "").split()) or ch.source
        out.append({"cite": ch.cite, "source": ch.source, "label": title,
                    "text": f"[{ch.source} · {ch.published_date.isoformat()}] {title}: {text}"})
        if len(out) >= MAX_DOC_EVIDENCE:
            break
    return out


def make_self_doc_source(client: RetrievalClient, embedder: Any, target: Target) -> SelfDocSource:
    """허용 문서가 있을 때 평가 기간 내 공시·IR·뉴스 조각을 retrieval에서 검색한다."""

    def doc_source(inp: EvaluationInput) -> list[SelfDocChunk]:
        dv = inp.ctx.data_version
        if not inp.ctx.allowed_document_keys or dv is None or not dv.embed:
            return []
        queries = list(dict.fromkeys(
            " ".join(f"{q.get('topic', '')} {q.get('q', '')}".split())
            for q in inp.questions if q.get("q") or q.get("topic")
        ))[:MAX_DOC_QUERIES]
        if not queries:
            return []
        try:
            vectors = embedder.encode(dv.embed, queries)
        except Exception:
            log.warning("자체 평가 질의 임베딩 실패(작업 %s)", inp.ctx.job_id, exc_info=True)
            return []

        async def work(call: Call) -> list[dict[str, Any]]:
            hits: list[dict[str, Any]] = []
            for vec in vectors:
                resp = await call("search_documents", {"query_embedding": vec, "top_k": DOC_TOP_K,
                                                       "corp_code": target.corp_code})
                hits.extend(resp.get("hits") or [])
            return hits

        try:
            hits = client.run(inp.ctx, work)
        except (RetrievalError, PipelineError):
            log.warning("자체 평가 문서 검색 실패(작업 %s)", inp.ctx.job_id, exc_info=True)
            return []

        chunks: list[SelfDocChunk] = []
        for h in hits:
            src = _ALLOWED_DOC_TYPES.get((h.get("doc_type") or "").upper())
            cite = str(h.get("cite") or "").strip()
            pub_raw = h.get("published_date")
            text = " ".join(str(h.get("text") or "").split())
            if not src or not cite or not pub_raw or not text:
                continue
            try:
                published = date.fromisoformat(pub_raw)
            except ValueError:
                continue
            if not (inp.window.start <= published <= inp.window.end):
                continue
            title = str(h.get("section") or h.get("document_key") or src)
            chunks.append(SelfDocChunk(cite=cite, source=src, published_date=published, title=title, text=text))
        return chunks

    return doc_source


def generate_self_issues(context: dict[str, Any], llm: LLM) -> SelfIssueDraft:
    """모양이 틀리면 오류를 알려 한 번 다시 부르고, 또 틀리면 PipelineError."""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
    ]
    schema = SelfIssueDraft.model_json_schema()
    for attempt in range(2):
        try:
            raw = llm(messages, schema)
        except PipelineError:
            raise PipelineError(LLM_FAILED) from None
        try:
            return SelfIssueDraft.model_validate(raw)
        except ValidationError as e:
            if attempt == 1:
                break
            errors = [{"loc": err["loc"], "msg": err["msg"]} for err in e.errors()[:5]]
            messages = [
                *messages,
                {"role": "assistant", "content": json.dumps(raw, ensure_ascii=False, default=str)},
                {"role": "user", "content": f"출력이 스키마와 맞지 않습니다: {json.dumps(errors, ensure_ascii=False, default=str)}. 스키마에 맞춰 다시 쓰세요."},
            ]
    raise PipelineError(LLM_FAILED)


def check_self_draft(
    draft: SelfIssueDraft,
    evidences: list[dict[str, Any]],
    questions: list[dict[str, Any]],
    claims: list[dict[str, Any]],
) -> IssueSection:
    """자체 평가 LLM 초안의 cite·ID·숫자를 확인한다. 고쳐 쓰지 않고 빼거나 비운다."""
    dropped, blanked = 0, []
    texts: dict[str, str] = {}
    labels: dict[str, str] = {}
    for ev in evidences:
        cite = ev["cite"]
        texts[cite] = f"{texts[cite]}\n{ev['text']}" if cite in texts else ev["text"]
        labels.setdefault(cite, ev.get("label") or ev["text"].split("\n", 1)[0])
    every = set().union(*(numbers(t) for t in texts.values())) if texts else set()

    issues: list[dict[str, Any]] = []
    allowed_by_issue: dict[str, set] = {}
    for i, x in enumerate(draft.issues):
        refs = [c for c in dict.fromkeys(x.cites) if c in texts]
        dropped += len(x.cites) - len(refs)
        if not refs or any(x.id == y["id"] for y in issues):
            dropped += 1
            continue
        allowed = set().union(*(numbers(texts[c]) for c in refs))
        allowed_by_issue[x.id] = allowed
        title = x.title
        if unsupported(title, allowed):
            blanked.append(f"issues[{i}].title")
            title = labels[refs[0]]
        issues.append({"id": x.id, "title": title, "reports": [], "cites": refs})

    rename = {x["id"]: f"i{k}" for k, x in enumerate(issues, 1)}
    for x in issues:
        x["id"] = rename[x["id"]]

    q_ids = {q["id"] for q in questions}
    matches: dict[str, dict[str, Any]] = {}
    for i, m in enumerate(draft.matches):
        if m.question not in q_ids or m.question in matches:
            dropped += 1
            continue
        issue = rename.get(m.issue) if m.issue is not None else None
        if m.issue is not None and issue is None:
            dropped += 1
        reason = m.reason
        if unsupported(reason, allowed_by_issue.get(m.issue, set())):
            blanked.append(f"matches[{i}].reason")
            reason = ""
        matches[m.question] = {"questionId": m.question, "issueId": issue, "reason": reason}

    claim_ids = {c["id"] for c in claims}
    missed = []
    for i, m in enumerate(draft.missed):
        if m.issue not in rename:
            dropped += 1
            continue
        refs = [c for c in dict.fromkeys(m.claims) if c in claim_ids]
        kind = m.kind if m.kind == "no_evidence" or refs else "no_evidence"
        reason = m.reason
        if unsupported(reason, allowed_by_issue.get(m.issue, set())):
            blanked.append(f"missed[{i}].reason")
            reason = ""
        missed.append({"issueId": rename[m.issue], "kind": kind,
                       "claims": refs if kind == "not_asked" else [], "reason": reason})

    summary = draft.summary
    if unsupported(summary, every):
        blanked.append("summary")
        summary = ""
    return IssueSection("self", issues, list(matches.values()), missed, summary, blanked, dropped)


def self_evaluate(
    inp: EvaluationInput,
    *,
    llm: LLM,
    quarter_source: QuarterSource | None = None,
    doc_source: SelfDocSource | None = None,
) -> IssueSection | None:
    """리포트가 0건일 때 확정 공시 실적·공시/IR/뉴스 근거로 자체 평가를 수행한다."""
    rows: dict[tuple[str, str], QuarterValue] = dict(inp.actuals)
    if quarter_source is not None and inp.ctx.data_version is not None:
        missing = [a for a in FIN_ACCOUNTS if (a, inp.quarter) not in rows]
        if missing:
            got, _ = _unpack(quarter_source(inp.ctx, missing))
            for r in got:
                rows.setdefault((r.account, r.period), r)

    fin_evidences = build_financial_evidences(inp.quarter, rows)
    doc_chunks: list[SelfDocChunk] = []
    if doc_source is not None:
        got_docs, _ = _unpack(doc_source(inp))
        doc_chunks = got_docs
    doc_evidences = build_doc_evidences(inp, doc_chunks)

    evidences = [*fin_evidences, *doc_evidences]
    if not evidences:
        return None

    context = {
        "quarter": quarter_label(inp.quarter),
        "evidences": [{"cite": ev["cite"], "source": ev["source"], "text": ev["text"]} for ev in evidences],
        "questions": [{"id": q["id"], "topic": q.get("topic", ""), "q": q.get("q", ""), "why": q.get("why", "")}
                      for q in inp.questions],
        "claims": inp.claims,
    }
    draft = generate_self_issues(context, llm)
    return check_self_draft(draft, evidences, inp.questions, inp.claims)


def make_self_evaluator(
    quarter_source: QuarterSource,
    llm: LLM,
    *,
    doc_source: SelfDocSource | None = None,
) -> Callable[[EvaluationInput], IssueSection | None]:
    def run(inp: EvaluationInput) -> IssueSection | None:
        return self_evaluate(inp, llm=llm, quarter_source=quarter_source, doc_source=doc_source)

    return run
