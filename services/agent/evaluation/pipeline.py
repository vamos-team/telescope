"""EVALUATION(예측 평가) 파이프라인: ① 실적 → ② 리포트 읽기 → ③ 가정 대조 → ④ 쟁점 대조(LLM) 또는 ④' 자체 평가 → ⑤ 확인·지표.

설계: docs/ai/agent-evaluation.md. 기준 시점은 JobContext에서, 평가 기간은 research가 보낸 payload에서만 읽는다.
숫자(차이율·정밀도·재현율)는 코드가 계산하고, LLM 글의 숫자는 질문 생성과 같은 규칙으로 확인한다.
"""

import hashlib
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from job_shell.jobs.pipeline import JobContext, PipelineError

from evaluation import issues as issues_module
from evaluation.guard import has_quote, strip_instructions
from evaluation.issues import IssueDraft, generate_issues
from evaluation.reports import Report, ReportFetch, ReportSource, Window, llm_text
from prediction.pipeline import TAG_ACCOUNT, Fetched, Target, _unpack, bn, numbers, unsupported
from prediction.questions import LLM

log = logging.getLogger(__name__)

RESULT_SCHEMA_VERSION = 1
CHECK_TOLERANCE = 5.0
EXCERPT_CHARS = 600
WINDOW_INVALID = "평가 기간이 올바르지 않아 평가할 수 없습니다."
NO_QUESTIONS = "평가할 예상 질문이 없습니다."
NO_REPORT_SUMMARY = "평가 기간에 발행된 애널리스트 리포트가 없어 질문 대조를 하지 않았습니다."
NO_QUOTE = "근거 문장을 확인하지 못해 맞힘으로 보지 않았습니다."

_QUARTER_RE = re.compile(r"^(\d{4})Q([1-4])$")


@dataclass(frozen=True)
class QuarterValue:
    """대상 회사 재무 수치 한 칸의 3개월 값(원)."""

    account: str
    period: str
    value: float
    cite: str | None
    cites: tuple[str, ...] = ()  # 3개월 값을 만든 모든 칸(누계 차감이면 두 칸). 비면 cite 하나


# (ctx, 계정 키 목록) → 3개월 값. 목록만 줘도 되고 Fetched로 경고를 함께 줘도 된다
QuarterSource = Callable[[JobContext, list[str]], "list[QuarterValue] | Fetched"]


@dataclass(frozen=True)
class EvaluationInput:
    """④' 자체 평가에 넘기는 입력. 질문·가정·주장에는 id(q1, a1, c1)가 붙어 있다."""

    ctx: JobContext
    quarter: str
    window: Window
    questions: list[dict[str, Any]]
    assumptions: list[dict[str, Any]]
    claims: list[dict[str, Any]]
    actuals: dict[tuple[str, str], QuarterValue]


@dataclass
class IssueSection:
    """쟁점 대조 결과. matches는 {questionId, issueId, reason}, missed는 {issueId, kind, claims, reason}.

    쟁점은 {id, title, reports[], cites[]}. 리포트 기반은 reports, 자체 평가는 cites로 출처를 단다.
    """

    basis: str
    issues: list[dict[str, Any]]
    matches: list[dict[str, Any]]
    missed: list[dict[str, Any]]
    summary: str
    blanked: list[str] = field(default_factory=list)
    dropped_ids: int = 0
    stripped: int = 0
    unquoted: int = 0


SelfEvaluate = Callable[[EvaluationInput], "IssueSection | None"]


def _get(d: dict[str, Any], *keys: str) -> Any:
    return next((d[k] for k in keys if k in d and d[k] is not None), None)


def _date(value: Any) -> date | None:
    try:
        return date.fromisoformat(value) if isinstance(value, str) else value if isinstance(value, date) else None
    except ValueError:
        return None


def quarter_label(quarter: str) -> str:
    """`2026Q2` → `2Q26`."""
    m = _QUARTER_RE.match(quarter)
    return f"{m.group(2)}Q{m.group(1)[2:]}" if m else quarter


def parse_window(ctx: JobContext, payload: dict[str, Any]) -> tuple[str, Window, date]:
    """(평가 분기, 리포트 기간(시작 ~ 기준 시점), 기간 끝). `예측 기준 시점 < 시작 ≤ 기준 시점 ≤ 끝`이 아니면 실패."""
    w = _get(payload, "window") or {}
    quarter = str(_get(w, "quarter") or "")
    start, end = _date(_get(w, "start", "from")), _date(_get(w, "end", "to"))
    pred_as_of = _date(_get(payload, "prediction_as_of_date", "predictionAsOfDate"))
    as_of = ctx.as_of_date
    if (not _QUARTER_RE.match(quarter) or None in (start, end, pred_as_of, as_of)
            or not pred_as_of < start <= as_of <= end):
        raise PipelineError(WINDOW_INVALID)
    return quarter, Window(start, as_of), end


def numbered(items: Any, prefix: str) -> list[dict[str, Any]]:
    """저장된 순서대로 1부터 번호를 단다(q1, a1). dict가 아닌 항목은 번호만 차지하고 빠진다."""
    if not isinstance(items, list):
        return []
    return [{**x, "id": f"{prefix}{i}"} for i, x in enumerate(items, 1) if isinstance(x, dict)]


def claim_list(review: Any) -> list[dict[str, Any]]:
    claims = (review or {}).get("claims") if isinstance(review, dict) else None
    out = []
    for i, c in enumerate(claims or [], 1):
        if isinstance(c, dict) and c.get("text"):
            cid = c.get("id") if isinstance(c.get("id"), str) and c.get("id") else f"c{i}"
            out.append({"id": cid, "text": str(c["text"])})
    return out


# ---------- ③ 가정 대조


def _cells(v: QuarterValue) -> list[str]:
    return list(v.cites) or ([v.cite] if v.cite else [])


def build_checks(
    assumptions: list[dict[str, Any]], rows: dict[tuple[str, str], QuarterValue], quarter: str
) -> tuple[list[dict[str, Any]], list[str]]:
    """가정 분기와 평가 분기의 3개월 값을 비교한다(agent-evaluation.md 2.3)."""
    checks, no_base, no_actual, zero_actual = [], [], [], []
    for a in assumptions:
        account = TAG_ACCOUNT.get(str(a.get("tag")))
        period = str(a.get("period") or "")
        if account is None or not _QUARTER_RE.match(period):
            continue
        base, actual = rows.get((account, period)), rows.get((account, quarter))
        if base is None:
            no_base.append(str(a.get("name") or a.get("tag")))
            continue
        if actual is None:
            no_actual.append(str(a.get("name") or a.get("tag")))
            continue
        if actual.value == 0:
            zero_actual.append(str(a.get("name") or a.get("tag")))
            continue
        diff = round((base.value - actual.value) / abs(actual.value) * 100, 1)
        value, act = bn(base.value), bn(actual.value)
        checks.append({"assumptionId": a["id"], "tag": a.get("tag"), "name": a.get("name") or a.get("tag"),
                       "period": period, "value": value, "actualPeriod": quarter, "actual": act, "unit": "십억원",
                       "diff": diff, "ok": abs(diff) <= CHECK_TOLERANCE,
                       "cite": base.cite, "cites": _cells(base), "assumptionCite": a.get("cite"),
                       "actualCite": actual.cite, "actualCites": _cells(actual)})
    warnings = []
    if no_actual:
        warnings.append(f"{quarter_label(quarter)} 실적이 아직 없어 가정({', '.join(no_actual)})을 대조하지 않았습니다")
    if no_base:
        warnings.append(f"가정 분기의 3개월 값을 찾지 못해 가정({', '.join(no_base)})을 대조하지 않았습니다")
    if zero_actual:
        warnings.append(f"{quarter_label(quarter)} 실적이 0이라 가정({', '.join(zero_actual)})의 차이를 계산하지 않았습니다")
    return checks, warnings


# ---------- ④ 쟁점 대조 (리포트)


def report_entries(reports: list[Report]) -> list[dict[str, Any]]:
    return [{"id": f"r{i}", "nid": r.nid, "cite": f"[report:{r.nid}]", "broker": r.broker,
             "publishedDate": r.published_date.isoformat(), "title": r.title, "url": r.url,
             "targetPrice": r.target_price, "opinion": r.opinion,
             "excerpt": (r.lead or r.text)[:EXCERPT_CHARS], "hasPdf": r.has_pdf}
            for i, r in enumerate(reports, 1)]


def report_section(
    reports: list[Report], questions: list[dict[str, Any]], claims: list[dict[str, Any]], llm: LLM
) -> IssueSection:
    ids = [f"r{i}" for i in range(1, len(reports) + 1)]
    bodies, stripped = {}, 0
    for rid, r in zip(ids, reports):
        bodies[rid], n = strip_instructions(llm_text(r))
        stripped += n
    texts = {rid: f"{r.title}\n{bodies[rid]}" for rid, r in zip(ids, reports)}
    context = {
        "reports": [{"id": rid, "broker": r.broker, "publishedDate": r.published_date.isoformat(), "title": r.title,
                     "targetPrice": r.target_price, "opinion": r.opinion, "text": bodies[rid]}
                    for rid, r in zip(ids, reports)],
        "questions": [{"id": q["id"], "topic": q.get("topic", ""), "q": q.get("q", ""), "why": q.get("why", "")}
                      for q in questions],
        "claims": claims,
    }
    draft = generate_issues(context, llm)
    section = check_draft(draft, texts, questions, claims)
    section.stripped = stripped
    return section


def check_draft(
    draft: IssueDraft, texts: dict[str, str], questions: list[dict[str, Any]], claims: list[dict[str, Any]]
) -> IssueSection:
    """LLM 초안의 ID·숫자를 확인한다(agent-evaluation.md 4.3). 고쳐 쓰지 않고 빼거나 비운다."""
    dropped, unquoted, blanked = 0, 0, []
    every = set().union(*(numbers(t) for t in texts.values())) if texts else set()

    issues: list[dict[str, Any]] = []
    allowed_by_issue: dict[str, set] = {}
    refs_by_issue: dict[str, list[str]] = {}
    for i, x in enumerate(draft.issues):
        refs = [r for r in dict.fromkeys(x.reports) if r in texts]
        dropped += len(x.reports) - len(refs)
        if not refs or any(x.id == y["id"] for y in issues):
            dropped += 1
            continue
        allowed = set().union(*(numbers(texts[r]) for r in refs))
        allowed_by_issue[x.id] = allowed
        refs_by_issue[x.id] = refs
        title = x.title
        if unsupported(title, allowed):
            blanked.append(f"issues[{i}].title")
            title = texts[refs[0]].split("\n", 1)[0]
        issues.append({"id": x.id, "title": title, "reports": refs, "cites": []})
    rename = {x["id"]: f"i{k}" for k, x in enumerate(issues, 1)}
    for x in issues:
        x["id"] = rename[x["id"]]
    issue_ids = set(rename.values())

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
        if issue is not None and not has_quote(reason, [texts[r] for r in refs_by_issue[m.issue]]):
            issue, reason = None, NO_QUOTE
            unquoted += 1
        elif unsupported(reason, allowed_by_issue.get(m.issue, set())):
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
        missed.append({"issueId": rename[m.issue], "kind": kind, "claims": refs if kind == "not_asked" else [], "reason": reason})

    summary = draft.summary
    if unsupported(summary, every):
        blanked.append("summary")
        summary = ""
    return IssueSection("report", issues, list(matches.values()), missed, summary, blanked, dropped, unquoted=unquoted)


# ---------- ⑤ 확인·지표


def prompt_hash() -> str:
    return hashlib.sha256(issues_module.SYSTEM_PROMPT.encode()).hexdigest()[:12]


def finish(section: IssueSection, questions: list[dict[str, Any]]) -> dict[str, Any]:
    """질문마다 판정을 하나씩 두고, 짝 없는 쟁점을 놓친 쟁점으로, 정밀도·재현율을 계산한다."""
    issue_ids = [x["id"] for x in section.issues]
    by_q = {m["questionId"]: m for m in section.matches}
    matches = []
    for q in questions:
        m = by_q.get(q["id"], {})
        issue = m.get("issueId") if m.get("issueId") in issue_ids else None
        matches.append({"questionId": q["id"], "question": q.get("q", ""), "issueId": issue,
                        "verdict": "hit" if issue else "off", "reason": m.get("reason", "")})
    covered = {m["issueId"] for m in matches if m["issueId"]}
    reasons = {m["issueId"]: m for m in section.missed}
    missed = [{"issueId": i, "kind": reasons.get(i, {}).get("kind", "no_evidence"),
               "claims": reasons.get(i, {}).get("claims", []), "reason": reasons.get(i, {}).get("reason", "")}
              for i in issue_ids if i not in covered]
    hits = sum(1 for m in matches if m["verdict"] == "hit")
    precision = round(hits / len(matches) * 100) if matches and issue_ids else None
    recall = round(len(covered) / len(issue_ids) * 100) if issue_ids else None
    basis_label = "리포트 쟁점" if section.basis == "report" else "공시·실적 쟁점"
    summary = section.summary or (
        f"예상 질문 {len(matches)}개 중 {hits}개가 {basis_label}과 맞았고, 쟁점 {len(issue_ids)}개 중 {len(missed)}개를 놓쳤습니다."
        if issue_ids else "")
    return {"issues": section.issues, "matches": matches, "missed": missed, "summary": summary,
            "precision": precision, "recall": recall}


# ---------- 전체


def run_evaluation(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    llm: LLM,
    quarter_source: QuarterSource,
    report_source: ReportSource,
    target: Target | None = None,
    self_evaluate: SelfEvaluate | None = None,
) -> dict[str, Any]:
    target = target or Target.from_env()
    quarter, window, end = parse_window(ctx, payload)
    prediction = _get(payload, "prediction") or {}
    questions = numbered(prediction.get("questions") if isinstance(prediction, dict) else None, "q")
    if not questions:
        raise PipelineError(NO_QUESTIONS)
    assumptions = numbered(prediction.get("assumptions"), "a")
    claims = claim_list(_get(payload, "review"))
    warnings: list[str] = []

    accounts = sorted({TAG_ACCOUNT[str(a.get("tag"))] for a in assumptions if str(a.get("tag")) in TAG_ACCOUNT})
    rows: dict[tuple[str, str], QuarterValue] = {}
    if accounts:
        got, w = _unpack(quarter_source(ctx, accounts))
        warnings += w
        rows = {(r.account, r.period): r for r in got}
    checks, w = build_checks(assumptions, rows, quarter)
    warnings += w

    fetched: ReportFetch = report_source(target.stock_code, window)
    warnings += fetched.warnings
    reports = fetched.reports
    if reports:
        section: IssueSection | None = report_section(reports, questions, claims, llm)
    else:
        section = self_evaluate(EvaluationInput(ctx, quarter, window, questions, assumptions, claims, rows)) \
            if self_evaluate else None
    done = finish(section, questions) if section else \
        {"issues": [], "matches": [], "missed": [], "summary": NO_REPORT_SUMMARY, "precision": None, "recall": None}

    return {
        "schemaVersion": RESULT_SCHEMA_VERSION,
        "target": {"quarter": quarter, "label": quarter_label(quarter), "company": target.stock_name,
                   "from": window.start.isoformat(), "to": end.isoformat(),
                   "asOfDate": window.end.isoformat()},
        "issueBasis": section.basis if section else None,
        "summary": done["summary"],
        "reports": report_entries(reports) if section and section.basis == "report" else [],
        "issues": done["issues"],
        "matches": done["matches"],
        "missed": done["missed"],
        "checks": checks,
        "precision": done["precision"],
        "recall": done["recall"],
        "meta": {
            "warnings": warnings,
            "blankedTexts": section.blanked if section else [],
            "droppedIds": section.dropped_ids if section else 0,
            "reportsRead": len(reports),
            "pdfRead": sum(1 for r in reports if r.has_pdf),
            "dataVersionId": ctx.data_version.id if ctx.data_version else None,
            "promptHash": prompt_hash(),
            "model": getattr(llm, "model", None),
            "strippedInstructions": section.stripped if section else 0,
            "unquotedHits": section.unquoted if section else 0,
        },
    }
