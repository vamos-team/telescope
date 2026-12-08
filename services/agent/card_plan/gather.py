"""② 후보 찾기: 해석 결과로 어떤 retrieval 도구를 어떤 인자로 부를지 코드가 정한다(설계 6장 ②).

결과가 비면 그 종류의 후보는 없다. 다른 회사·전체 문서로 넓혀 다시 찾지 않는다.
범위(기준 시점·허용 문서·판)는 자료 함수가 ctx의 연결 헤더로 retrieval에 보낸다.

- 기간: 물은 기간 중 기준 시점까지 공시된 분기만 쓴다. 물은 분기가 모두 공시 전이면 공시된 최신 분기를 쓰고 경고를 남긴다.
- 시각화: research가 받는 MVP 대시보드 패널 ID(docs/frontend/canvas-cards.md D30)로 낸다. 회사 패널은 SKT 연결 기준이라
  SKT에만 내고, 3사 비교(peer_opm)는 비교 낱말이 있을 때 회사와 상관없이 낸다. 값이 있는지는 같은 계산의 build_chart로 본다.
- 문서: 그 기간의 해당 회사 IR·공시 원문(허용 문서 키로 찾음)을 먼저 두고, 임베딩 검색 결과를 뒤에 더한다.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from job_shell.jobs.pipeline import JobContext

from analysis.sources import CardSkipped, Chunk
from card_plan.interpret import period_end, period_start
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
PEER_WORDS = ("3사", "경쟁사", "업계", "타사")
BASIS, UNIT = "consolidated", "eok"
LIMITS = {"table": 6, "dash": 4, "doc": 6, "news": 10}
NO_DATA_VERSION = "활성 데이터 판이 없어 공시 표·시각화·뉴스를 찾지 않았습니다."
NO_EMBED = "문서 검색 모델이 없어 문서를 찾지 않았습니다."
NEWS_UNAVAILABLE = "뉴스를 조회하지 못해 뉴스 없이 골랐습니다."
UNPUBLISHED = "{asked} 실적은 기준 시점에 아직 공시되지 않아 {used} 자료를 씁니다."
SNIPPET = 300
DART_LAG = timedelta(days=100)  # 분기 끝 뒤 이 기간 안에 낸 공시 원문을 그 분기 보고서로 본다

_CITE = re.compile(r"^\[(.+)#r(\d+)c(\d+)\]$")
_IR_KEY = re.compile(r"^ir:(\d{8}):(\d{4}Q[1-4])@")


@dataclass(frozen=True)
class CardPlanSources:
    financials: Callable[[JobContext, dict[str, Any]], dict[str, Any]]
    chart: Callable[[JobContext, dict[str, Any]], dict[str, Any]]
    search: Callable[..., list[Chunk]]
    news: Callable[[JobContext, dict[str, Any]], dict[str, Any]]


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


def _tables(ctx: JobContext, interp: Interpretation, company: str, sources: CardPlanSources,
            warnings: list[str]) -> list[Candidate]:
    body = sources.financials(ctx, {"corp_code": CORP_CODES[company], "accounts": interp.accounts,
                                    "basis": BASIS, "cumulative": False, "max_quarters": 8})
    cur, warning = resolve_quarters(interp.periods, body.get("quarters") or [])
    if warning and warning not in warnings:
        warnings.append(warning)
    order = cur + [_prior(q) for q in cur]
    groups: dict[str, dict[str, Any]] = {}
    for row in body.get("rows") or []:
        m = _CITE.match(row.get("cite") or "")
        if not m or row.get("quarter") not in order:
            continue
        g = groups.setdefault(m[1], {"rows": set(), "cols": set(), "quarters": set(), "dates": set(), "lines": []})
        g["rows"].add(int(m[2]))
        g["cols"].add(int(m[3]))
        g["quarters"].add(row["quarter"])
        if row.get("rcept_date"):
            g["dates"].add(date.fromisoformat(row["rcept_date"]))
        g["lines"].append(f"{row['account']} {row['quarter']} {row.get('value')}")
    out = []
    for table_id, g in sorted(groups.items(), key=lambda kv: min(order.index(q) for q in kv[1]["quarters"])):
        if not g["dates"]:
            continue
        period = max(g["quarters"])
        out.append(Candidate(id="", kind="table", fields={"tableId": table_id, "rows": sorted(g["rows"]),
                                                          "cols": sorted(g["cols"])},
                             title=f"{company} {period} 공시 표", snippet=", ".join(g["lines"])[:SNIPPET],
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


def _docs(ctx: JobContext, payload: dict[str, Any], interp: Interpretation, company: str,
          sources: CardPlanSources, can_search: bool) -> list[Candidate]:
    by_version = {str(d["document_version_id"]): str(d["document_id"]) for d in payload.get("allowed_documents") or []}
    query = " ".join([interp.query, *interp.keywords]).strip()
    out: list[Candidate] = []
    seen: set[str] = set()

    period = _period_docs(payload, interp, company)
    if period:
        versions = [str(d["document_version_id"]) for d in period]
        hits: dict[str, list[Chunk]] = {}
        if can_search and query:
            for ch in sources.search(ctx, query, company, versions):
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
    for ch in sources.search(ctx, query, company, None):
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
        if has_version:
            if interp.accounts:
                found["table"] += _tables(ctx, interp, company, sources, warnings)
            found["dash"] += _charts(ctx, interp, prompt, company, sources, chart_cache)
            found["news"] += _news(ctx, interp, company, sources, warnings)
        found["doc"] += _docs(ctx, payload, interp, company, sources, has_embed)
    found["dash"] = list({c.fields["panel"]: c for c in reversed(found["dash"])}.values())[::-1]
    prefix = {"table": "t", "dash": "c", "doc": "d", "news": "n"}
    out: list[Candidate] = []
    for kind, cands in found.items():
        for i, c in enumerate(cands[:LIMITS[kind]], start=1):
            out.append(Candidate(**{**c.__dict__, "id": f"{prefix[kind]}{i}"}))
    return out, warnings
