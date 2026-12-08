"""② 후보 찾기: 해석 결과로 어떤 retrieval 도구를 어떤 인자로 부를지 코드가 정한다(설계 6장 ②).

결과가 비면 그 종류의 후보는 없다. 다른 회사·전체 문서로 넓혀 다시 찾지 않는다.
범위(기준 시점·허용 문서·판)는 자료 함수가 ctx의 연결 헤더로 retrieval에 보낸다.

- 기간: 물은 기간 중 기준 시점까지 공시된 분기만 쓴다. 물은 분기가 모두 공시 전이면 공시된 최신 분기를 쓰고 경고를 남긴다.
- 시각화: research가 받는 MVP 대시보드 패널 ID(docs/frontend/canvas-cards.md D30)로 낸다. 회사 패널은 SKT 연결 기준이라
  SKT에만 내고, 3사 비교(peer_opm)는 비교 낱말이 있을 때 회사와 상관없이 낸다. 값이 있는지는 같은 계산의 build_chart로 본다.
- 문서: 사건 낱말이 행에 든 원문 표가 있는 공시·IR(search_document_tables)을 맨 앞에, 그 기간의 해당 회사 IR·공시 원문
  (허용 문서 키로 찾음)을 다음에, 임베딩 검색 결과를 뒤에 둔다. 같은 문서는 한 번만 낸다.
- 원문 표 검색·문서 검색이 실패하면 그 후보만 빼고 경고를 남긴다. 재무표·시각화 후보는 그대로 낸다.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from job_shell.jobs.pipeline import JobContext

from analysis.sources import CardSkipped, Chunk
from card_plan.interpret import latest_quarter, period_end, period_start
from card_plan.models import Candidate, Interpretation

CORP_CODES = {"SKT": "00159023", "KT": "00190321", "LGU+": "00231363", "SKB": "00243988"}
CHUNK_COMPANY = {"SK브로드밴드": "SKB"}
PANEL_COMPANY = "SKT"  # MVP 회사 패널은 SKT 연결 기준

# MVP 패널 ID → (제목, 값 확인용 build_chart 프리셋, 기간)
PANELS: dict[str, tuple[str, str, str]] = {
    "plq_rev": ("SKT 분기 매출", "perf_combo", "q"),
    "plq_op": ("SKT 분기 영업이익", "perf_combo", "q"),
    "plq_opm": ("SKT 분기 영업이익률", "perf_combo", "q"),
    "pl_rev": ("SKT 연간 매출", "perf_combo", "y"),
    "pl_op": ("SKT 연간 영업이익", "perf_combo", "y"),
    "pl_opm": ("SKT 연간 영업이익률", "perf_combo", "y"),
    "kpis": ("SKT 주요 지표", "kpis", "y"),
    "bs_le": ("SKT 부채·자본", "bs_le", "y"),
    "bs_dr": ("SKT 부채비율", "stab_ratios", "y"),
    "bs_cur": ("SKT 유동자산·유동부채", "stab_ratios", "y"),
    "cf_act": ("SKT 활동별 현금흐름", "cf_act", "y"),
    "cf_fcf": ("SKT 잉여현금흐름", "cf_act", "y"),
    "capex": ("SKT CapEx·유형자산 감가상각비", "capex_combo", "y"),
    "capex_ratio": ("SKT CapEx/감가상각비 비율", "capex_combo", "y"),
    "peer_opm": ("영업이익률 3사 비교", "peer_opm", "y"),
}
# 계정 → (분기일 때 패널, 연간일 때 패널)
ACCOUNT_PANELS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "revenue": (("plq_rev",), ("pl_rev",)),
    "op_income": (("plq_op", "plq_opm"), ("pl_op", "pl_opm")),
    "net_income": (("kpis",), ("kpis",)),
    "total_liabilities": (("bs_le", "bs_dr"), ("bs_le", "bs_dr")),
    "total_equity": (("bs_le", "bs_dr"), ("bs_le", "bs_dr")),
    "current_assets": (("bs_cur",), ("bs_cur",)),
    "current_liabilities": (("bs_cur",), ("bs_cur",)),
    "ocf": (("cf_act", "cf_fcf"), ("cf_act", "cf_fcf")),
    "investing_cf": (("cf_act",), ("cf_act",)),
    "financing_cf": (("cf_act",), ("cf_act",)),
    "capex": (("capex", "capex_ratio"), ("capex", "capex_ratio")),
    "ppe_depreciation": (("capex", "capex_ratio"), ("capex", "capex_ratio")),
    "depreciation": (("capex", "capex_ratio"), ("capex", "capex_ratio")),
}
# 표 후보의 제목·내용을 LLM과 사람이 읽을 수 있게 쓴다. 계정 키 → (이름, 재무제표). 재무제표가 계정만으로 정해지지 않으면 None
ACCOUNT_NAMES: dict[str, tuple[str, str | None]] = {
    "revenue": ("매출액", "손익계산서"), "op_income": ("영업이익", "손익계산서"),
    "pretax_income": ("법인세비용차감전순이익", "손익계산서"), "net_income": ("당기순이익", "손익계산서"),
    "cogs": ("매출원가", "손익계산서"), "sga": ("판매비와관리비", "손익계산서"),
    "interest_expense": ("이자비용", "손익계산서"), "depreciation": ("감가상각비", None),
    "ppe_depreciation": ("유형자산 감가상각비", None),
    "ocf": ("영업활동 현금흐름", "현금흐름표"), "investing_cf": ("투자활동 현금흐름", "현금흐름표"),
    "financing_cf": ("재무활동 현금흐름", "현금흐름표"), "capex": ("유형자산 취득(CapEx)", "현금흐름표"),
    "total_assets": ("자산총계", "재무상태표"), "total_liabilities": ("부채총계", "재무상태표"),
    "total_equity": ("자본총계", "재무상태표"), "current_assets": ("유동자산", "재무상태표"),
    "current_liabilities": ("유동부채", "재무상태표"), "cash": ("현금및현금성자산", "재무상태표"),
    "ppe": ("유형자산", "재무상태표"), "borrowings": ("차입금", "재무상태표"),
}
EOK = 100_000_000  # query_financials 값은 원 단위다. 단위 변환은 코드가 한다(LLM에 맡기지 않는다)
PEER_WORDS = ("3사", "경쟁사", "업계", "타사")
BASIS, UNIT = "consolidated", "eok"
LIMITS = {"table": 6, "dash": 4, "doc": 6, "news": 10}
NO_DATA_VERSION = "활성 데이터 판이 없어 공시 표·시각화·뉴스를 찾지 않았습니다."
NO_EMBED = "문서 검색 모델이 없어 문서를 찾지 않았습니다."
NEWS_UNAVAILABLE = "뉴스를 조회하지 못해 뉴스 없이 골랐습니다."
TABLES_UNAVAILABLE = "원문 표를 검색하지 못해 원문 표 없이 골랐습니다."
DOC_SEARCH_UNAVAILABLE = "문서를 검색하지 못해 문서 검색 결과 없이 골랐습니다."
TABLE_SEARCH_LIMIT = 5
MIN_QUARTERS, MAX_QUARTERS = 8, 40  # query_financials 분기 창. 40은 retrieval 상한
UNPUBLISHED = "{asked} 실적은 기준 시점에 아직 공시되지 않아 {used} 자료를 씁니다."
SNIPPET = 300
DART_LAG = timedelta(days=100)  # 분기 끝 뒤 이 기간 안에 낸 공시 원문을 그 분기 보고서로 본다

_CITE = re.compile(r"^\[(.+)#r(\d+)c(\d+)\]$")
_IR_KEY = re.compile(r"^ir:(\d{8}):(\d{4}Q[1-4])@")
_QUARTER = re.compile(r"^\d{4}Q[1-4]$")


class SearchUnavailable(Exception):
    """문서 검색(임베딩·Chroma)을 쓸 수 없다. 작업을 실패시키지 않고 경고로 남긴다."""


@dataclass(frozen=True)
class CardPlanSources:
    financials: Callable[[JobContext, dict[str, Any]], dict[str, Any]]
    chart: Callable[[JobContext, dict[str, Any]], dict[str, Any]]
    search: Callable[..., list[Chunk]]  # 쓸 수 없으면 SearchUnavailable
    news: Callable[[JobContext, dict[str, Any]], dict[str, Any]]  # 쓸 수 없으면 {"unavailable": True}
    tables: Callable[[JobContext, dict[str, Any]], dict[str, Any]]  # 쓸 수 없으면 {"unavailable": True}


def _wanted(periods: list[str]) -> list[str]:
    """물은 기간의 분기들(늦은 순)."""
    out: list[str] = []
    for p in periods:
        qs = [p] if "Q" in p else [f"{p}Q{q}" for q in range(4, 0, -1)]
        out += [q for q in qs if q not in out]
    return sorted(out, reverse=True)


def _prior(quarter: str) -> str:
    y, q = quarter.split("Q")
    return f"{int(y) - 1}Q{q}"


def resolve_quarters(periods: list[str], available: list[str]) -> tuple[list[str], str | None]:
    """물은 분기 중 공시된 것(늦은 순). 모두 공시 전이면 공시된 최신 분기 하나와 경고."""
    wanted = _wanted(periods)
    cur = [q for q in wanted if q in set(available)]
    if cur or not available:
        return cur, None
    last = max(available)
    later = [q for q in wanted if q > last]
    if not later:
        return [], None
    return [last], UNPUBLISHED.format(asked=min(later), used=last)


def _shown_cite(row: dict[str, Any]) -> tuple[str | None, Any, str]:
    """표 카드가 가리킬 칸. 분기 값에 cite가 없으면(현금흐름처럼 누적에서 뺀 계산값) 그 분기 공시의 누적 칸을 쓴다.
    표 카드는 공시 표를 그대로 보여 주므로, 요약에도 그 칸의 값(누적)을 쓴다."""
    if row.get("cite"):
        return row["cite"], row.get("value"), ""
    for i in (row.get("derived") or {}).get("inputs") or []:
        if i.get("cite") and i.get("rcept_no") == row.get("rcept_no"):
            return i["cite"], i.get("value"), "(누적)"
    return None, None, ""


def _eok(value: Any) -> str:
    return "값 없음" if value is None else f"{round(value / EOK):,}억원"


def _statement(accounts: set[str]) -> str:
    names = {ACCOUNT_NAMES.get(a, (a, None))[1] for a in accounts}
    return names.pop() if len(names) == 1 and None not in names else "공시 표"


def _quarter_index(quarter: str) -> int:
    y, q = quarter.split("Q")
    return int(y) * 4 + int(q) - 1


def _window(event: str | None, as_of: date) -> int:
    """query_financials가 돌려줄 분기 수. 사건 시기가 기본 창(8분기)보다 오래되면 그 분기까지 늘린다."""
    if event is None:
        return MIN_QUARTERS
    span = _quarter_index(latest_quarter(as_of)) - _quarter_index(event) + 1
    return max(MIN_QUARTERS, min(MAX_QUARTERS, span))


def event_quarter(hits: list[dict[str, Any]], payload: dict[str, Any]) -> str | None:
    """사건 낱말이 든 원문 표(허용 문서) 중 가장 이른 기간. LLM의 기억이 아니라 검색된 문서로 사건 시기를 정한다."""
    allowed = {str(d["document_version_id"]) for d in payload.get("allowed_documents") or []}
    quarters = [t["period"] for t in hits
                if str(t.get("document_version_id")) in allowed and _QUARTER.match(t.get("period") or "")]
    return min(quarters, key=_quarter_index) if quarters else None


def _tables(ctx: JobContext, interp: Interpretation, company: str, sources: CardPlanSources,
            warnings: list[str], event: str | None = None) -> list[Candidate]:
    assert ctx.as_of_date is not None
    body = sources.financials(ctx, {"corp_code": CORP_CODES[company], "accounts": interp.accounts,
                                    "basis": BASIS, "cumulative": False, "max_quarters": _window(event, ctx.as_of_date)})
    cur, warning = resolve_quarters(interp.periods, body.get("quarters") or [])
    # 사용자가 기간을 말하지 않았으면 공시된 최신 분기를 쓰는 것이 당연해 경고하지 않는다
    if warning and not interp.period_defaulted and warning not in warnings:
        warnings.append(warning)
    extra = [event] if event and event not in cur and event in set(body.get("quarters") or []) else []
    order = cur + extra + [q for q in (_prior(q) for q in cur) if q not in extra]
    groups: dict[str, dict[str, Any]] = {}
    for row in body.get("rows") or []:
        cite, value, label = _shown_cite(row)
        m = _CITE.match(cite or "")
        if not m or row.get("quarter") not in order:
            continue
        g = groups.setdefault(m[1], {"rows": set(), "cols": set(), "quarters": set(), "dates": set(), "lines": [],
                                     "accounts": set()})
        g["rows"].add(int(m[2]))
        g["cols"].add(int(m[3]))
        g["quarters"].add(row["quarter"])
        if row.get("rcept_date"):
            g["dates"].add(date.fromisoformat(row["rcept_date"]))
        g["accounts"].add(row["account"])
        name = ACCOUNT_NAMES.get(row["account"], (row["account"], None))[0]
        g["lines"].append(f"{name} {row['quarter']}{label} {_eok(value)}")
    out = []
    for table_id, g in sorted(groups.items(), key=lambda kv: min(order.index(q) for q in kv[1]["quarters"])):
        if not g["dates"]:
            continue
        period = max(g["quarters"])
        mark = " (문서에서 찾은 사건 시기)" if extra and period == extra[0] else ""
        out.append(Candidate(id="", kind="table", fields={"tableId": table_id, "rows": sorted(g["rows"]),
                                                          "cols": sorted(g["cols"])},
                             title=f"{company} {period} {_statement(g['accounts'])}{mark}", snippet=", ".join(g["lines"])[:SNIPPET],
                             published_date=max(g["dates"]), company=company, period=period))
    return out


def _quarterly(periods: list[str], as_of: date) -> bool:
    return any("Q" in p or int(p) >= as_of.year for p in periods)


def _charts(ctx: JobContext, interp: Interpretation, prompt: str, company: str,
            sources: CardPlanSources, cache: dict[tuple[str, str, str], dict | None]) -> list[Candidate]:
    assert ctx.as_of_date is not None
    idx = 0 if _quarterly(interp.periods, ctx.as_of_date) else 1
    panels: list[str] = []
    if company == PANEL_COMPANY:
        panels += [p for a in interp.accounts for p in ACCOUNT_PANELS.get(a, ((), ()))[idx]]
    if any(w in prompt for w in PEER_WORDS):
        panels.append("peer_opm")
    out = []
    for panel in dict.fromkeys(panels):
        title, kind, per = PANELS[panel]
        key = (kind, PANEL_COMPANY if kind != "peer_opm" else company, per)
        if key not in cache:
            try:
                cache[key] = sources.chart(ctx, {"kind": kind, "company": key[1], "period": per, "basis": BASIS,
                                                 "unit": UNIT})
            except CardSkipped:
                cache[key] = None
        spec = cache[key]
        points = [pt for s in (spec or {}).get("series") or [] for pt in s.get("points") or []]
        dates = [date.fromisoformat(pt["published_date"]) for pt in points
                 if pt.get("value") is not None and pt.get("published_date")]
        if not dates:
            continue
        out.append(Candidate(id="", kind="dash", fields={"panel": panel}, title=title,
                             snippet=(spec or {}).get("subtitle") or "", published_date=max(dates), company=company))
    return out


def _period_docs(payload: dict[str, Any], interp: Interpretation, company: str) -> list[dict[str, Any]]:
    """그 기간 해당 회사의 IR(문서 키의 분기)과 공시 원문(분기 끝 뒤 DART_LAG 안 발행). IR이 없으면 최신 IR의 분기를 쓴다."""
    corp = CORP_CODES[company]
    docs = [d for d in payload.get("allowed_documents") or [] if d.get("company") == company and d.get("doc_version")]
    irs = {m[2]: d for d in docs if (m := _IR_KEY.match(d["doc_version"])) and m[1] == corp}
    quarters = [q for q in _wanted(interp.periods) if q in irs]
    if not quarters and irs:
        quarters = [max(irs)]
    out: list[dict[str, Any]] = []
    for q in quarters:
        out.append({**irs[q], "_title": f"{company} IR 자료 {q}"})
        end = period_end(q)
        assert end is not None
        for d in docs:
            pub = date.fromisoformat(str(d["published_date"]))
            if d["doc_version"].startswith("dart:") and end < pub <= end + DART_LAG:
                out.append({**d, "_title": f"{company} 공시 원문 {q}"})
    return out


def _doc_kind(doc_version: str) -> str:
    return "IR 자료" if doc_version.startswith("ir:") else "공시 원문"


def _table_hits(ctx: JobContext, interp: Interpretation, company: str, sources: CardPlanSources,
                warnings: list[str]) -> list[dict[str, Any]]:
    """사건 낱말이 행에 든 원문 표(search_document_tables). 판(DuckDB)만 쓰고 임베딩은 쓰지 않는다."""
    if not interp.keywords or ctx.data_version is None:
        return []
    body = sources.tables(ctx, {"corp_code": CORP_CODES[company], "keywords": interp.keywords,
                                "limit": TABLE_SEARCH_LIMIT})
    if body.get("unavailable"):
        if TABLES_UNAVAILABLE not in warnings:
            warnings.append(TABLES_UNAVAILABLE)
        return []
    return list(body.get("tables") or [])


def _table_docs(payload: dict[str, Any], company: str, hits: list[dict[str, Any]]) -> list[Candidate]:
    """사건 낱말이 행에 든 원문 표가 있는 문서. 일치한 행을 요약으로 넘겨 고르기의 근거로 쓴다."""
    docs = {str(d["document_version_id"]): d for d in payload.get("allowed_documents") or []}
    out: list[Candidate] = []
    for t in hits:
        d = docs.get(str(t["document_version_id"]))
        if d is None:
            continue
        section = t.get("section") or t.get("title") or ""
        matched = " / ".join(" | ".join(r) for r in t.get("rows") or [])
        header = " | ".join(t.get("header") or [])
        out.append(Candidate(id="", kind="doc", fields={"documentId": str(d["document_id"])},
                             title=" · ".join(x for x in (f"{company} {_doc_kind(d.get('doc_version') or '')} "
                                                          f"{t.get('period') or ''}".strip(), section) if x),
                             snippet=((f"{section}: " if section else "") + f"{matched} (열: {header})")[:SNIPPET],
                             published_date=date.fromisoformat(t["published_date"]), company=company))
    return out


def _search(ctx: JobContext, sources: CardPlanSources, query: str, company: str, versions: list[str] | None,
            warnings: list[str]) -> list[Chunk]:
    try:
        return sources.search(ctx, query, company, versions)
    except SearchUnavailable:
        if DOC_SEARCH_UNAVAILABLE not in warnings:
            warnings.append(DOC_SEARCH_UNAVAILABLE)
        return []


def _docs(ctx: JobContext, payload: dict[str, Any], interp: Interpretation, company: str,
          sources: CardPlanSources, can_search: bool, warnings: list[str],
          hits: list[dict[str, Any]]) -> list[Candidate]:
    by_version = {str(d["document_version_id"]): str(d["document_id"]) for d in payload.get("allowed_documents") or []}
    query = " ".join([interp.query, *interp.keywords]).strip()
    out: list[Candidate] = []
    seen: set[str] = set()
    for c in _table_docs(payload, company, hits):
        if c.fields["documentId"] not in seen:
            seen.add(c.fields["documentId"])
            out.append(c)

    period = _period_docs(payload, interp, company)
    if period:
        versions = [str(d["document_version_id"]) for d in period]
        hits: dict[str, list[Chunk]] = {}
        if can_search and query:
            for ch in _search(ctx, sources, query, company, versions, warnings):
                hits.setdefault(ch.document_version_id, []).append(ch)
        for d in period:
            v = str(d["document_version_id"])
            if by_version[v] in seen:
                continue
            seen.add(by_version[v])
            out.append(Candidate(id="", kind="doc", fields={"documentId": by_version[v]}, title=d["_title"],
                                 snippet=" … ".join(c.text for c in hits.get(v, []))[:SNIPPET],
                                 published_date=date.fromisoformat(str(d["published_date"])), company=company))

    if not (can_search and query):
        return out
    groups: dict[str, list[Chunk]] = {}
    for ch in _search(ctx, sources, query, company, None, warnings):
        if CHUNK_COMPANY.get(ch.company or "", ch.company) != company or ch.document_version_id not in by_version:
            continue
        groups.setdefault(ch.document_version_id, []).append(ch)
    for v, chs in groups.items():
        if by_version[v] in seen:
            continue
        seen.add(by_version[v])
        out.append(Candidate(id="", kind="doc", fields={"documentId": by_version[v]}, title=chs[0].title,
                             snippet=" … ".join(c.text for c in chs)[:SNIPPET],
                             published_date=max(c.published_date for c in chs), company=company))
    return out


def _news(ctx: JobContext, interp: Interpretation, company: str, sources: CardPlanSources,
          warnings: list[str]) -> list[Candidate]:
    if not interp.keywords:
        return []
    start = period_start(interp.periods[0])
    assert start is not None
    start = date(start.year, start.month - 3, 1) if start.month > 3 else date(start.year - 1, start.month + 9, 1)
    body = sources.news(ctx, {"corp_code": CORP_CODES[company], "keywords": interp.keywords,
                              "date_from": start.isoformat(), "limit": LIMITS["news"]})
    if body.get("unavailable"):
        if NEWS_UNAVAILABLE not in warnings:
            warnings.append(NEWS_UNAVAILABLE)
        return []
    return [Candidate(id="", kind="news", fields={"articleId": a["article_id"]}, title=a["title"],
                      snippet=(a.get("description") or "")[:SNIPPET],
                      published_date=date.fromisoformat(a["published_date"]), company=company,
                      extra={"publisher": a.get("publisher")})
            for a in body.get("articles") or []]


def gather(ctx: JobContext, payload: dict[str, Any], interp: Interpretation, prompt: str,
           sources: CardPlanSources) -> tuple[list[Candidate], list[str]]:
    warnings: list[str] = []
    found: dict[str, list[Candidate]] = {k: [] for k in LIMITS}
    has_version = ctx.data_version is not None
    has_embed = has_version and bool(ctx.data_version.embed)
    if not has_version:
        warnings.append(NO_DATA_VERSION)
    if not has_embed:
        warnings.append(NO_EMBED)
    chart_cache: dict[tuple[str, str, str], dict | None] = {}
    for company in interp.companies:
        hits = _table_hits(ctx, interp, company, sources, warnings)
        # 문장에 기간이 없을 때만 문서에서 찾은 사건 시기의 표를 더한다
        event = event_quarter(hits, payload) if interp.period_defaulted else None
        if has_version:
            if interp.accounts:
                found["table"] += _tables(ctx, interp, company, sources, warnings, event)
            found["dash"] += _charts(ctx, interp, prompt, company, sources, chart_cache)
            found["news"] += _news(ctx, interp, company, sources, warnings)
        found["doc"] += _docs(ctx, payload, interp, company, sources, has_embed, warnings, hits)
    found["dash"] = list({c.fields["panel"]: c for c in reversed(found["dash"])}.values())[::-1]
    # 여러 회사가 걸린 기사는 회사마다 찾혀 겹친다. 같은 기사는 처음 것 하나만 후보로 둔다(카드 중복 방지)
    found["news"] = list({c.fields["articleId"]: c for c in reversed(found["news"])}.values())[::-1]
    prefix = {"table": "t", "dash": "c", "doc": "d", "news": "n"}
    out: list[Candidate] = []
    for kind, cands in found.items():
        for i, c in enumerate(cands[:LIMITS[kind]], start=1):
            out.append(Candidate(**{**c.__dict__, "id": f"{prefix[kind]}{i}"}))
    return out, warnings
