"""보고서 도구(#831, docs/ai/agent-report.md 6.3). 묶음 밖 ID는 retrieval을 부르지 않고 거절한다."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from job_shell.jobs.pipeline import DataVersionScope, JobContext
from report.bundles import bundle_of
from report.scope import Scope
from report.tools import SUBMIT, ReportToolbox

CTX = JobContext(job_id="r1", as_of_date=date(2026, 3, 31), allowed_document_version_ids=frozenset({"41"}),
                 data_version=DataVersionScope(id=3, duckdb_path="x"))
SKT = "20260318000532:D320000"
ARTICLE = "0123456789abcdef"
CARDS = [{"id": "m1", "kind": "memo", "text": "질문"}, {"id": "t1", "kind": "table", "tableId": SKT, "rows": [5, 6],
         "cols": [0, 1]}, {"id": "d1", "kind": "doc", "docId": "17"}, {"id": "n1", "kind": "doc", "docId": f"news:{ARTICLE}"}]


def line(row: int, col: int, value: float, unit: str = "억원") -> dict[str, Any]:
    cite = f"[{SKT}#r{row}c{col}]"
    return {cite: {"cite": cite, "cardId": "t1", "row": row, "col": col, "value": value, "unit": unit, "label": "영업이익",
                   "period": "2025Q4", "company": "SKT", "source": "공시"}}


def scope() -> Scope:
    bundle = bundle_of({"cards": CARDS}, ["m1", "t1", "d1", "n1"], "질문")
    return Scope(bundle=bundle, cards={c["id"]: c for c in CARDS}, table_ids={SKT: "t1"}, doc_versions={"41": "d1"},
                 news_ids={ARTICLE: "n1"}, lines={**line(5, 0, 530.0), **line(6, 0, 8400.0)}, companies=["SKT"])


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def call(self, ctx: JobContext, tool: str, args: dict[str, Any], **_: Any) -> dict[str, Any]:
        self.calls.append((tool, args))
        if tool == "get_news_articles":
            return {"articles": [{"article_id": ARTICLE, "title": "SKT 실적", "description": "요약", "body_text": "본문",
                                  "published_date": "2026-03-01", "publisher": "연합", "corp_codes": ["00159023"]}],
                    "missing": []}
        return {"tool": tool, **args}


def run(box: ReportToolbox, name: str, **args: Any) -> dict[str, Any]:
    return json.loads(box.run(name, json.dumps(args, ensure_ascii=False)))


def test_specs_end_with_submit():
    names = [s["function"]["name"] for s in ReportToolbox(CTX, scope(), FakeClient()).specs()]
    assert names[-1] == SUBMIT
    assert {"list_bundle_cards", "get_filing_table", "get_document_unit", "get_news_articles", "calculate"} <= set(names)


def test_out_of_bundle_table_is_refused():
    client = FakeClient()
    box = ReportToolbox(CTX, scope(), client)

    assert run(box, "get_filing_table", table_id="20260320000999:D320000")["error"] == "OUT_OF_BUNDLE"
    assert run(box, "get_document_unit", document_version_id="99", unit_id="p1")["error"] == "OUT_OF_BUNDLE"
    assert run(box, "get_news_articles", article_ids=["ffffffffffffffff"])["error"] == "OUT_OF_BUNDLE"
    assert client.calls == []


def test_bundle_table_is_read():
    client = FakeClient()
    run(ReportToolbox(CTX, scope(), client), "get_filing_table", table_id=SKT)
    assert client.calls[0][0] == "get_filing_table" and client.calls[0][1]["table_id"] == SKT


def test_document_unit_of_bundle_doc_is_read():
    client = FakeClient()
    run(ReportToolbox(CTX, scope(), client), "get_document_unit", document_version_id="41", unit_id="p4")
    assert client.calls == [("get_document_unit", {"document_version_id": "41", "unit_id": "p4"})]


def test_news_returns_title_and_summary_only():
    got = run(ReportToolbox(CTX, scope(), FakeClient()), "get_news_articles", article_ids=[ARTICLE])
    [article] = got["articles"]
    assert set(article) <= {"article_id", "title", "summary", "published_date", "company"}
    assert article["summary"] == "요약"


def test_list_bundle_cards_needs_no_retrieval():
    client = FakeClient()
    got = run(ReportToolbox(CTX, scope(), client), "list_bundle_cards")
    assert [c["cardId"] for c in got["cards"]] == ["m1", "t1", "d1", "n1"]
    assert client.calls == []


def test_calculate_reads_bundle_cells():
    box = ReportToolbox(CTX, scope(), FakeClient())
    assert run(box, "calculate", op="ratio", inputs=[{"cardId": "t1", "r": 5, "c": 0}, {"cardId": "t1", "r": 6, "c": 0}]) \
        == {"value": 6.3, "display": "6.3%"}
    assert run(box, "calculate", op="ratio", inputs=[{"cardId": "t1", "r": 5, "c": 0},
                                                     {"cardId": "t1", "r": 9, "c": 0}])["error"] == "NO_CELL"


def test_calls_are_counted_and_unknown_tool_is_not():
    box = ReportToolbox(CTX, scope(), FakeClient())
    run(box, "list_bundle_cards")
    run(box, "get_filing_table", table_id=SKT)
    assert run(box, "search_news", q="x")["error"] == "UNKNOWN_TOOL"
    assert box.calls == 2
