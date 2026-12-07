"""② 후보 찾기: 해석 결과로 어떤 retrieval 도구를 어떤 인자로 부를지 코드가 정한다(설계 6장 ②).

결과가 비면 그 종류의 후보는 없다. 다른 회사·기간·전체 문서로 넓혀 다시 찾지 않는다.
범위(기준 시점·허용 문서·판)는 자료 함수가 ctx의 연결 헤더로 retrieval에 보낸다.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from job_shell.jobs.pipeline import JobContext

from analysis.sources import CardSkipped, Chunk
from card_plan.interpret import period_end
from card_plan.models import Candidate, Interpretation

CORP_CODES = {"SKT": "00159023", "KT": "00190321", "LGU+": "00231363", "SKB": "00243988"}
CHART_COMPANIES = ("SKT", "KT", "LGU+")
CHUNK_COMPANY = {"SK브로드밴드": "SKB"}

PRESETS: dict[str, tuple[str, ...]] = {
    "revenue": ("perf_combo", "growth_rev_op"),
    "op_income": ("perf_combo", "growth_rev_op"),
    "net_income": ("margin_lines",),
    "total_liabilities": ("stab_ratios", "bs_le"),
    "total_equity": ("stab_ratios", "bs_le"),
    "current_assets": ("stab_ratios", "bs_le"),
    "current_liabilities": ("stab_ratios", "bs_le"),
    "ocf": ("cf_act",),
    "investing_cf": ("cf_act",),
    "financing_cf": ("cf_act",),
    "capex": ("capex_combo",),
    "ppe_depreciation": ("capex_combo",),
    "depreciation": ("capex_combo",),
}
PEER_WORDS = ("3사", "경쟁사", "업계", "타사")
BASIS, UNIT = "consolidated", "eok"
LIMITS = {"table": 6, "dash": 4, "doc": 6, "news": 10}
NO_DATA_VERSION = "활성 데이터 판이 없어 공시 표·시각화·뉴스를 찾지 않았습니다."
NO_EMBED = "문서 검색 모델이 없어 문서를 찾지 않았습니다."
NEWS_UNAVAILABLE = "뉴스를 조회하지 못해 뉴스 없이 골랐습니다."
SNIPPET = 300

_CITE = re.compile(r"^\[(.+)#r(\d+)c(\d+)\]$")


@dataclass(frozen=True)
class CardPlanSources:
    financials: Callable[[JobContext, dict[str, Any]], dict[str, Any]]
    chart: Callable[[JobContext, dict[str, Any]], dict[str, Any]]
    search: Callable[..., list[Chunk]]
    news: Callable[[JobContext, dict[str, Any]], dict[str, Any]]


def _quarters(periods: list[str]) -> set[str]:
    """해석한 기간과 그 전년 같은 기간의 분기들."""
    out: set[str] = set()
    for p in periods:
        if "Q" in p:
            y, q = p.split("Q")
            out |= {p, f"{int(y) - 1}Q{q}"}
        else:
            y = int(p)
            out |= {f"{yy}Q{q}" for yy in (y, y - 1) for q in range(1, 5)}
    return out


def _period_start(period: str) -> date:
    end = period_end(period)
    assert end is not None
    return date(end.year, end.month - 2, 1) if "Q" in period else date(end.year, 1, 1)


def _minus_quarter(d: date) -> date:
    return date(d.year, d.month - 3, d.day) if d.month > 3 else date(d.year - 1, d.month + 9, d.day)


def _tables(ctx: JobContext, interp: Interpretation, company: str, sources: CardPlanSources) -> list[Candidate]:
    body = sources.financials(ctx, {"corp_code": CORP_CODES[company], "accounts": interp.accounts,
                                    "basis": BASIS, "cumulative": False, "max_quarters": 8})
    keep = _quarters(interp.periods)
    groups: dict[str, dict[str, Any]] = {}
    for row in body.get("rows") or []:
        m = _CITE.match(row.get("cite") or "")
        if not m or row.get("quarter") not in keep:
            continue
        g = groups.setdefault(m[1], {"rows": set(), "cols": set(), "quarters": set(), "dates": set(), "lines": []})
        g["rows"].add(int(m[2]))
        g["cols"].add(int(m[3]))
        g["quarters"].add(row["quarter"])
        if row.get("rcept_date"):
            g["dates"].add(date.fromisoformat(row["rcept_date"]))
        g["lines"].append(f"{row['account']} {row['quarter']} {row.get('value')}")
    out = []
    for table_id, g in groups.items():
        if not g["dates"]:
            continue
        period = max(g["quarters"])
        out.append(Candidate(id="", kind="table", fields={"tableId": table_id, "rows": sorted(g["rows"]),
                                                          "cols": sorted(g["cols"])},
                             title=f"{company} {period} 공시 표", snippet=", ".join(g["lines"])[:SNIPPET],
                             published_date=max(g["dates"]), company=company, period=period))
    return out


def _charts(ctx: JobContext, interp: Interpretation, prompt: str, company: str,
            sources: CardPlanSources) -> list[Candidate]:
    if company not in CHART_COMPANIES:
        return []
    period = "q" if any("Q" in p for p in interp.periods) else "y"
    kinds = list(dict.fromkeys(k for a in interp.accounts for k in PRESETS.get(a, ())))
    plans = [(k, period) for k in kinds]
    if any(w in prompt for w in PEER_WORDS):
        plans.append(("peer_opm", "y"))
    out = []
    for kind, per in plans:
        try:
            spec = sources.chart(ctx, {"kind": kind, "company": company, "period": per, "basis": BASIS, "unit": UNIT})
        except CardSkipped:
            continue
        points = [pt for s in spec.get("series") or [] for pt in s.get("points") or []]
        dates = [date.fromisoformat(pt["published_date"]) for pt in points
                 if pt.get("value") is not None and pt.get("published_date")]
        if not dates:
            continue
        out.append(Candidate(id="", kind="dash", fields={"panel": f"v2:{kind}:{company}:{per}:{BASIS}:{UNIT}"},
                             title=spec.get("title") or kind, snippet=spec.get("subtitle") or "",
                             published_date=max(dates), company=company))
    return out


def _docs(ctx: JobContext, payload: dict[str, Any], interp: Interpretation, company: str,
          sources: CardPlanSources) -> list[Candidate]:
    by_version = {str(d["document_version_id"]): str(d["document_id"]) for d in payload.get("allowed_documents") or []}
    query = " ".join([interp.query, *interp.keywords]).strip()
    if not query:
        return []
    groups: dict[str, list[Chunk]] = {}
    for ch in sources.search(ctx, query, company, None):
        if CHUNK_COMPANY.get(ch.company or "", ch.company) != company or ch.document_version_id not in by_version:
            continue
        groups.setdefault(ch.document_version_id, []).append(ch)
    return [Candidate(id="", kind="doc", fields={"documentId": by_version[v]}, title=chs[0].title,
                      snippet=" … ".join(c.text for c in chs)[:SNIPPET],
                      published_date=max(c.published_date for c in chs), company=company)
            for v, chs in groups.items()]


def _news(ctx: JobContext, interp: Interpretation, company: str, sources: CardPlanSources,
          warnings: list[str]) -> list[Candidate]:
    if not interp.keywords:
        return []
    start = _minus_quarter(_period_start(interp.periods[0]))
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
    for company in interp.companies:
        if has_version:
            if interp.accounts:
                found["table"] += _tables(ctx, interp, company, sources)
                found["dash"] += _charts(ctx, interp, prompt, company, sources)
            found["news"] += _news(ctx, interp, company, sources, warnings)
        if has_embed:
            found["doc"] += _docs(ctx, payload, interp, company, sources)
    prefix = {"table": "t", "dash": "c", "doc": "d", "news": "n"}
    out: list[Candidate] = []
    for kind, cands in found.items():
        for i, c in enumerate(cands[:LIMITS[kind]], start=1):
            out.append(Candidate(**{**c.__dict__, "id": f"{prefix[kind]}{i}"}))
    return out, warnings
