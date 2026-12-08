"""⑤ charts: 고른 카드 범위에서 만들 수 있는 차트 허용 목록과, LLM이 고른 차트의 계산·검사(docs/ai/agent-summary.md 6장 ⑤).

공통 시각화 도구(docs/ai/visualization.md, ChartSpec v1)의 `build_chart`를 그대로 쓴다. LLM은 허용 목록의 id만 고른다.
차트의 숫자는 retrieval이 계산하고, 코드가 기간을 근거 범위로 자르고 기준 시점을 다시 확인한다.
"""

from __future__ import annotations

import logging
import re
from datetime import date
from typing import Any

from analysis.nodes.expand import CHART_BASIS, CHART_COMPANIES, QUARTER_KINDS, _period_end
from analysis.sources import CardSkipped, ChartSource
from job_shell.jobs.pipeline import JobContext, PipelineError

log = logging.getLogger(__name__)

MAX_CHARTS = 2
UNIT = "eok"
DROPPED_WARNING = "고른 근거 범위에서 만들 수 없는 차트는 넣지 않았습니다."
# 프리셋 → (LLM에 보일 이름, 대표 계정 태그). 그 회사의 근거 줄에 대표 계정이 모두 있을 때만 허용한다.
# kpis(지표 타일)와 peer_opm(3사 순위)은 그 대시보드 카드를 골랐을 때만 다룬다(kpis는 차트가 아니라 뺀다)
PRESETS: dict[str, tuple[str, frozenset[str]]] = {
    "perf_combo": ("매출·영업이익·영업이익률", frozenset({"rev", "op"})),
    "growth_rev_op": ("매출·영업이익 성장률", frozenset({"rev", "op"})),
    "margin_lines": ("영업이익률·순이익률", frozenset({"op", "ni"})),
    "bs_le": ("부채총계·자본총계", frozenset({"L", "E"})),
    "stab_ratios": ("부채비율·유동비율", frozenset({"L", "E"})),
    "cf_act": ("영업·투자·재무활동 현금흐름과 FCF", frozenset({"cfo"})),
    "capex_combo": ("CapEx와 유형자산 감가상각비", frozenset({"capex"})),
}
PEER_NAME = "3사 영업이익률 순위"
BASIS_OF = {v: k for k, v in CHART_BASIS.items()}  # 연결 → consolidated
PERIOD_NAME = {"y": "연간", "q": "분기"}
_CAMEL_RE = re.compile(r"_([a-z])")


def option_id(args: dict[str, str]) -> str:
    return ":".join(args[k] for k in ("kind", "company", "period", "basis"))


def _span(periods: list[str], quarterly: bool) -> tuple[str, str] | None:
    """근거 줄 기간의 가장 이른~가장 늦은 라벨. 연간 차트는 연도(`2025`), 분기 차트는 분기(`2025Q4`)로 견준다."""
    labels = sorted({p for p in periods if "Q" in p} if quarterly else {p[:4] for p in periods})
    return (labels[0], labels[-1]) if labels else None


def chart_options(lines: dict[str, dict[str, Any]], dash_charts: list[dict[str, str]]) -> list[dict[str, Any]]:
    """허용 목록. 항목: id, name(LLM에 보임), args(build_chart 인자), span(남길 기간 범위)."""
    by_scope: dict[tuple[str, str], dict[str, Any]] = {}
    for line in lines.values():
        basis = BASIS_OF.get(line.get("basis"))
        if line.get("source") != "공시" or line.get("company") not in CHART_COMPANIES or basis is None or not line.get("period"):
            continue
        scope = by_scope.setdefault((line["company"], basis), {"tags": set(), "periods": []})
        scope["tags"].update(line.get("tags") or [])
        scope["periods"].append(str(line["period"]))

    options: dict[str, dict[str, Any]] = {}

    def add(kind: str, company: str, period: str, basis: str, name: str, periods: list[str]) -> None:
        span = _span(periods, period == "q")
        if span is None:
            return
        args = {"kind": kind, "company": company, "period": period, "basis": basis, "unit": UNIT}
        options.setdefault(option_id(args), {
            "id": option_id(args), "args": args, "span": span,
            "name": f"{company} {name} ({PERIOD_NAME[period]}, {CHART_BASIS[basis]})",
        })

    for (company, basis), scope in by_scope.items():
        for kind, (name, needed) in PRESETS.items():
            if needed <= scope["tags"]:
                add(kind, company, "y", basis, name, scope["periods"])
                if kind in QUARTER_KINDS:
                    add(kind, company, "q", basis, name, scope["periods"])
    # 고른 대시보드 카드의 프리셋은 그 회사·기준으로 늘 허용한다. 기간 범위는 그 카드에서 나온 근거 줄의 기간이다
    for args in dash_charts:
        if args["kind"] == "kpis":
            continue
        periods = [str(ln["period"]) for ln in lines.values()
                   if str(ln.get("cite", "")).startswith("[dash:") and ln.get("group") == _group(args) and ln.get("period")]
        name = PEER_NAME if args["kind"] == "peer_opm" else PRESETS[args["kind"]][0]
        add(args["kind"], args["company"], args["period"], args["basis"], name, periods)
    return list(options.values())


def _group(args: dict[str, str]) -> str:
    """analysis `_dash_lines`가 근거 줄에 남기는 차트 이름과 같은 모양."""
    return "chart:" + option_id(args)


def _camel(value: Any) -> Any:
    """MCP의 snake_case ChartSpec → 화면 HTTP와 같은 camelCase."""
    if isinstance(value, dict):
        return {_CAMEL_RE.sub(lambda m: m.group(1).upper(), k): _camel(v) for k, v in value.items()}
    return [_camel(v) for v in value] if isinstance(value, list) else value


def _trim(spec: dict[str, Any], span: tuple[str, str], as_of: date) -> dict[str, Any] | None:
    """근거 기간 범위와 기준 시점 안의 라벨·점만 남긴 스펙(snake_case). 값이 있는 점이 없으면 None."""
    keep = [i for i, label in enumerate(spec["labels"])
            if span[0] <= label <= span[1] and _period_end(label) <= as_of]
    series = []
    for s in spec["series"]:
        points = []
        for i in keep:
            pt = dict(s["points"][i])
            published = pt.get("published_date")
            if pt.get("value") is not None and (not published or date.fromisoformat(published) > as_of):
                pt.update(value=None, cites=[], published_date=None)
            points.append(pt)
        series.append({**s, "points": points})
    if not any(pt.get("value") is not None for s in series for pt in s["points"]):
        return None
    missing = sum(pt.get("value") is None for s in series for pt in s["points"])
    return {**spec, "labels": [spec["labels"][i] for i in keep], "series": series, "missing_count": missing}


def build_charts(ctx: JobContext, picks: list[Any], options: list[dict[str, Any]],
                 charts: ChartSource | None) -> tuple[list[dict[str, Any]], int]:
    """LLM이 고른 차트(`{id, claims}`)를 계산한다. (항목 목록, 허용 목록 밖이거나 만들지 못해 버린 수). claimIndexes는 초안의 주장 순번 그대로다(verify가 다시 매긴다)."""
    by_id = {o["id"]: o for o in options}
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    dropped = 0
    for pick in picks:
        # 같은 차트를 또 골랐거나 상한을 넘은 것은 조용히 버린다. "만들 수 없는 차트"가 아니라서 버린 수에 세지 않는다
        if pick.id in seen or len(out) >= MAX_CHARTS:
            continue
        seen.add(pick.id)
        option = by_id.get(pick.id)
        if option is None or charts is None or ctx.as_of_date is None:
            dropped += 1
            continue
        args = option["args"]
        try:
            spec = _trim(charts(ctx, args), option["span"], ctx.as_of_date)
        except (CardSkipped, PipelineError) as e:
            # 차트 하나를 못 만들어도 정리 전체를 실패시키지 않는다
            log.info("정리 차트를 만들지 못했습니다(작업 %s, %s): %s", ctx.job_id, pick.id, type(e).__name__)
            spec = None
        if spec is None:
            dropped += 1
            continue
        version = spec.pop("data_version_id", None)
        cites = list(dict.fromkeys(c for s in spec["series"] for pt in s["points"] for c in pt.get("cites") or []))
        out.append({
            "key": f"ch{len(out) + 1}",
            "claimIndexes": list(dict.fromkeys(i for i in pick.claims if i >= 0)),
            "panel": f"v2:{option_id(args)}:{UNIT}",
            "args": dict(args),
            "spec": {**_camel(spec), "dataset": {"dataVersionId": version}},
            "cites": cites,
        })
    return out, dropped
