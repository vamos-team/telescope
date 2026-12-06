"""대시보드 카드 펼치기 시험(#454). retrieval `build_chart` 응답(ChartSpec v1, docs/ai/visualization.md 3장)을 흉내 낸
FastMCP 서버를 메모리 안에서 붙인다."""

import json
from datetime import date

import pytest
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import PipelineError
from job_shell.jobs.results import check_result

from analysis import make_analysis_pipeline
from analysis.nodes.expand import dash_cite, expand
from analysis.nodes.judge import sufficient
from analysis.retrieval import FAILED_MESSAGE, METRIC_TAGS, RetrievalClient, chart_source
from analysis.sources import Sources
from test_analysis_graph import FakeLLM
from test_analysis_retrieval import ctx, payload

PANEL = "v2:perf_combo:SKT:y:consolidated:eok"


def point(value, published="2026-03-10", cites=None):
    # 점마다 다른 공시 셀(값으로 구분). 같은 값을 다른 패널로 보여 줘도 셀은 같다
    cites = [f"[IS_{published[:4]}#r0c{int(value or 0)}]"] if cites is None else list(cites)
    return {"value": value, "cites": cites, "published_date": published, "cites_complete": True}


def spec(kind="perf_combo", basis="consolidated"):
    # 2026 연간 값은 기간이 기준 시점(2026-08-31) 뒤에 끝나 줄을 만들지 않는다
    labels = ["2024", "2025", "2026"]
    if kind == "peer_opm":
        return {"kind": kind, "title": "3사 영업이익률 순위", "basis": basis, "labels": ["2025"], "series": [
            {"name": "LGU+", "company": "LGU+", "format": "percent", "points": [point(7.25)]},
            {"name": "SKT", "company": "SKT", "format": "percent", "points": [point(None)]}]}
    return {"kind": kind, "title": "SKT 매출·영업이익·영업이익률", "basis": basis, "labels": labels, "series": [
        {"name": "매출", "company": "SKT", "format": "amount",
         "points": [point(17_608.04, "2025-03-11"), point(17_940.6), point(18_000)]},
        {"name": "영업이익", "company": "SKT", "format": "amount",
         # 2025 값의 근거 공시가 기준 시점 뒤에 접수됐다
         "points": [point(1_753.2, "2025-03-11"), point(1_100, "2026-09-01"), point(1)]},
        {"name": "영업이익률", "company": "SKT", "format": "percent",
         "points": [point(9.956, "2025-03-11"), point(None), point(1)]},
    ]}


class Recorder:
    def __init__(self):
        self.calls: list[dict] = []
        self.headers: list[dict] = []
        server = FastMCP("fake-retrieval")

        @server.tool
        def build_chart(kind: str, company: str | None = None, period: str = "y", basis: str = "consolidated",
                        unit: str = "bil") -> dict:
            self.calls.append({"kind": kind, "company": company, "period": period, "basis": basis, "unit": unit})
            if company == "KT":
                raise ToolError(json.dumps({"code": "INVALID_QUERY", "message": "가짜 오류"}))
            if company == "LGU+" and kind != "peer_opm":
                raise ToolError(json.dumps({"code": "DATA_VERSION_NOT_FOUND", "message": "가짜 오류"}))
            return spec(kind, basis)

        self.server = server

    def __call__(self, headers):
        self.headers.append(headers)
        return self.server


def expand_dash(*panels, recorder=None, data_version=True):
    recorder = recorder or Recorder()
    client = RetrievalClient("http://unused/mcp/", "k", connect=recorder)
    sources = Sources(tables=lambda *a: [], doc_card=lambda *a: None, search=lambda *a: [], tags=METRIC_TAGS,
                      charts=chart_source(client))
    body = payload(*({"id": f"x{i}", "kind": "dash", "panel": p} for i, p in enumerate(panels)))
    if not data_version:
        body["data_version"] = None
    return expand({"ctx": ctx(), "payload": body}, sources), recorder


def test_dash_card_becomes_evidence_lines_with_dash_cites():
    out, recorder = expand_dash(PANEL)
    # 패널 단위(eok)가 아니라 결과 기본 단위(십억원)로 계산한다. 범위는 작업 헤더로 간다
    assert recorder.calls == [{"kind": "perf_combo", "company": "SKT", "period": "y", "basis": "consolidated",
                               "unit": "bil"}]
    assert recorder.headers[0]["X-Scope-As-Of-Date"] == "2026-08-31"
    assert out["skipped"] == []
    op = "%EC%98%81%EC%97%85%EC%9D%B4%EC%9D%B5"  # encodeURIComponent("영업이익")
    assert set(out["lines"]) == {
        f"[dash:{PANEL}#%EB%A7%A4%EC%B6%9C@2024]", f"[dash:{PANEL}#%EB%A7%A4%EC%B6%9C@2025]", f"[dash:{PANEL}#{op}@2024]",
        f"[dash:{PANEL}#{op}%EB%A5%A0@2024]",
    }
    line = out["lines"][f"[dash:{PANEL}#%EB%A7%A4%EC%B6%9C@2025]"]
    assert line == {"cite": f"[dash:{PANEL}#%EB%A7%A4%EC%B6%9C@2025]", "cardIds": ["x0"], "source": "공시", "company": "SKT",
                    "tags": ["rev"], "label": "매출", "period": "2025", "value": 17_940.6, "unit": "십억원",
                    "edited": False, "text": None, "publishedDate": "2026-03-10", "basis": "연결", "change": None,
                    "group": "chart:perf_combo:SKT:y:consolidated", "cells": ["[IS_2026#r0c17940]"]}
    ratio = out["lines"][f"[dash:{PANEL}#{op}%EB%A5%A0@2024]"]
    assert (ratio["value"], ratio["unit"], ratio["tags"]) == (10.0, "%", ["op"])
    assert out["cards"]["x0"]["title"] == "대시보드 카드 SKT 매출·영업이익·영업이익률"


def test_peer_chart_lines_use_series_company():
    out, _ = expand_dash("v2:peer_opm:LGU+:y:consolidated:bil")
    [(cite, line)] = out["lines"].items()
    assert cite == "[dash:v2:peer_opm:LGU+:y:consolidated:bil#LGU%2B@2025]"
    assert (line["company"], line["label"], line["value"], line["tags"]) == ("LGU+", "영업이익률", 7.2, ["op"])


@pytest.mark.parametrize(("kind", "period"), [("kpis", "y"), ("stab_ratios", "y"), ("perf_combo", "q"),
                                              ("growth_rev_op", "q")])
def test_annual_only_panels_are_built_yearly(kind, period):
    _, recorder = expand_dash(f"v2:{kind}:SKT:q:separate:tril")
    assert recorder.calls[0]["period"] == period and recorder.calls[0]["basis"] == "separate"


def test_unsupported_panels_are_skipped_without_calling():
    out, recorder = expand_dash("v2:op_bridge:SKT:y:consolidated:eok", "kpi", "v2:kpis:SKB:y:consolidated:eok", None,
                                "v2:perf_combo:SKT:y:consolidated:INVALID")
    assert recorder.calls == []
    assert out["skipped"] == [{"cardId": f"x{i}", "reason": "DASH_NOT_SUPPORTED"} for i in range(5)]


def test_dash_without_chart_source_or_data_version_is_skipped():
    out, recorder = expand_dash(PANEL, data_version=False)
    assert recorder.calls == [] and out["skipped"] == [{"cardId": "x0", "reason": "NO_DATA_VERSION"}]
    body = payload({"id": "x0", "kind": "dash", "panel": PANEL})
    sources = Sources(tables=lambda *a: [], doc_card=lambda *a: None, search=lambda *a: [], tags=METRIC_TAGS)
    assert expand({"ctx": ctx(), "payload": body}, sources)["skipped"] == [{"cardId": "x0", "reason": "DASH_NOT_SUPPORTED"}]


def test_invalid_query_skips_card_and_other_errors_fail_job():
    out, _ = expand_dash("v2:kpis:KT:y:consolidated:eok", PANEL)
    assert out["skipped"] == [{"cardId": "x0", "reason": "INVALID_QUERY"}]
    assert out["lines"]  # 다른 대시보드 카드는 그대로 펼친다
    with pytest.raises(PipelineError) as e:
        expand_dash("v2:kpis:LGU+:y:consolidated:eok")
    assert e.value.user_message == FAILED_MESSAGE


def test_lines_respect_as_of_even_if_retrieval_did_not():
    out, _ = expand_dash(PANEL)
    for line in out["lines"].values():
        assert line["publishedDate"] <= "2026-08-31" and line["period"] != "2026"
    assert date.fromisoformat(max(line["publishedDate"] for line in out["lines"].values())) <= date(2026, 8, 31)


def test_graph_cites_dash_lines_as_evidence():
    client = RetrievalClient("http://unused/mcp/", "k", connect=Recorder())
    sources = Sources(tables=lambda *a: [], doc_card=lambda *a: None, search=lambda *a: [], tags=METRIC_TAGS,
                      charts=chart_source(client))
    body = payload({"id": "x0", "kind": "dash", "panel": PANEL},
                   {"id": "m1", "kind": "memo", "text": "SKT 매출은 2025년에 늘었다."})
    body["canvas"]["links"] = [{"id": "l1", "source": "m1", "target": "x0", "memo": None}]
    def judge(data, _):  # 후보 앞 두 개를 근거로 고른다
        ev = [{"cite": c["cite"], "fit": "같은 계정", "ok": True} for c in data["candidates"][:2]]
        return {"evidence": ev, "verdict": "충분", "need": None, "nextQuery": None}

    result = make_analysis_pipeline(FakeLLM(judge=judge), sources)(ctx(), body)
    assert check_result(JobType.ANALYSIS, result) is None
    [claim] = result["review"]["claims"]
    assert claim["evidence"] and all(e["cite"].startswith(f"[dash:{PANEL}#") for e in claim["evidence"])
    assert all(e["source"] == "공시" and e["publishedDate"] <= "2026-08-31" for e in claim["evidence"])


def test_same_chart_in_other_units_is_not_independent_evidence():
    # 같은 패널을 억원·십억원 카드로 올려도 조회는 같은 차트다. 두 줄을 서로 다른 근거로 세지 않는다
    out, _ = expand_dash(PANEL, PANEL.replace(":eok", ":bil"))
    rev = "#%EB%A7%A4%EC%B6%9C@2025]"
    a, b = f"[dash:{PANEL}{rev}", f"[dash:{PANEL.replace(':eok', ':bil')}{rev}"
    assert out["lines"][a]["value"] == out["lines"][b]["value"]
    evidence = [{"cite": a, "ok": True}, {"cite": b, "ok": True}]
    assert sufficient(evidence, out["lines"]) is False
    # 같은 차트라도 기간이 다르면 퍼진 근거다
    assert sufficient([*evidence, {"cite": f"[dash:{PANEL}#%EB%A7%A4%EC%B6%9C@2024]", "ok": True}], out["lines"]) is True


def test_same_disclosure_cell_in_other_presets_counts_once():
    # kpis와 perf_combo의 2025 매출은 같은 공시 셀이다. 다른 패널로 보여 줘도 한 근거다
    kpis = "v2:kpis:SKT:y:consolidated:bil"
    out, _ = expand_dash(PANEL, kpis)
    a, b = f"[dash:{PANEL}#%EB%A7%A4%EC%B6%9C@2025]", f"[dash:{kpis}#%EB%A7%A4%EC%B6%9C@2025]"
    assert sufficient([{"cite": a, "ok": True}, {"cite": b, "ok": True}], out["lines"]) is False
    # 같은 공시 셀을 표 카드로 올린 줄과도 겹친다
    table = {"[IS_2026#r0c17940]": {"source": "공시", "period": "2025Q4", "change": None}}
    lines = {**out["lines"], **table}
    assert sufficient([{"cite": a, "ok": True}, {"cite": "[IS_2026#r0c17940]", "ok": True}], lines) is False


def test_dash_cite_uses_period_label_not_column():
    # 기준 시점으로 기간 수가 달라져도 같은 기간을 가리킨다(화면은 최신 스펙, agent는 기준 시점 스펙)
    assert dash_cite("v2:perf_combo:SKT:q:consolidated:eok", "매출", "2025Q3") == \
        "[dash:v2:perf_combo:SKT:q:consolidated:eok#%EB%A7%A4%EC%B6%9C@2025Q3]"


def test_duplicate_dash_cards_preserve_ownership_regardless_of_order():
    # 같은 패널을 카드 두 개(a, b)로 올려도 cite는 중복 생성하지 않고 두 카드 소속을 모두 보존한다(#459)
    card_a = {"id": "a", "kind": "dash", "panel": PANEL, "memo": "A 카드 관점 주장이다."}
    card_b = {"id": "b", "kind": "dash", "panel": PANEL, "memo": "B 카드 관점 주장이다."}

    def run_order(cards):
        client = RetrievalClient("http://unused/mcp/", "k", connect=Recorder())
        sources = Sources(tables=lambda *a: [], doc_card=lambda *a: None, search=lambda *a: [], tags=METRIC_TAGS,
                          charts=chart_source(client))
        body = payload(*cards)
        expanded = expand({"ctx": ctx(), "payload": body}, sources)
        assert expanded["lines"]
        for line in expanded["lines"].values():
            assert set(line["cardIds"]) == {"a", "b"}

        seen: dict[str, list[tuple[str, bool]]] = {}

        def extract(data, _):
            return {
                "memos": [{"key": m["key"], "kind": "의견"} for m in data["memoSentences"]],
                "claims": [{"id": m["key"], "text": m["text"], "tags": [], "company": None}
                           for m in data["memoSentences"]],
            }

        def judge(data, _):
            seen[data["claim"]["text"]] = [(c["cite"], c["linked"]) for c in data["candidates"]]
            ev = [{"cite": c["cite"], "fit": "같은 카드 대시보드", "ok": True} for c in data["candidates"][:2]]
            return {"evidence": ev, "verdict": "충분", "need": None, "nextQuery": None}

        result = make_analysis_pipeline(FakeLLM(extract=extract, judge=judge), sources)(ctx(), body)
        assert check_result(JobType.ANALYSIS, result) is None
        by_card = {c["cardId"]: ([e["cite"] for e in c["evidence"]], c["verdict"]) for c in result["review"]["claims"]}
        return seen, by_card

    seen_ab, res_ab = run_order([card_a, card_b])
    seen_ba, res_ba = run_order([card_b, card_a])

    assert seen_ab == seen_ba
    assert res_ab == res_ba
    for text in ("A 카드 관점 주장이다.", "B 카드 관점 주장이다."):
        assert seen_ab[text]
        assert all(cite.startswith(f"[dash:{PANEL}#") and linked for cite, linked in seen_ab[text])
    for cid in ("a", "b"):
        cites, verdict = res_ab[cid]
        assert len(cites) == 2 and verdict == "충분"
