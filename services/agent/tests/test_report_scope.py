"""보고서 범위와 카드 값(#831, docs/ai/agent-report.md 6.2 ①). 묶음 카드만 허용 목록에 들고, 값은 억원 근거 줄로 펼친다."""

from __future__ import annotations

from datetime import date
from typing import Any

from analysis.sources import TableCell
from job_shell.jobs.pipeline import DataVersionScope, JobContext
from report.scope import NO_EVIDENCE_WARNING, UPLOAD_DOC_WARNING, build_scope, bundle_cards_view
from summary.expand import SummarySources

SKT = "20260318000532:D320000"
KT = "20260319000111:D320000"
OUT = "20260320000999:D320000"
ARTICLE = "0123456789abcdef"
CTX = JobContext(job_id="r1", as_of_date=date(2026, 3, 31), allowed_document_version_ids=frozenset({"41", "42"}),
                 data_version=DataVersionScope(id=3, duckdb_path="duckdb/finance-7.duckdb"))
ALLOWED = [
    {"document_id": "17", "document_version_id": "41", "doc_version": "ir:00159023:2025Q4@a", "company": "SKT",
     "published_date": "2026-02-10"},
    {"document_id": "18", "document_version_id": "42", "company": "SKT", "published_date": "2026-02-11"},
]


def _cell(row, col, company, value, unit="억원") -> TableCell:
    return TableCell(row=row, col=col, label="영업이익", tag="op", company=company, period="2025Q4", value=value,
                     unit=unit, basis="연결", published_date=date(2026, 3, 18), months=3)


CELLS = {SKT: [_cell(5, 0, "SKT", 1_000_000_000_000.0, unit="원")], KT: [_cell(5, 0, "KT", 420.3)],
         OUT: [_cell(5, 0, "LGU+", 99.0)]}
SOURCES = SummarySources(tables=lambda ctx, dv, card: list(CELLS.get(card["tableId"], [])),
                         doc_card=lambda ctx, doc, card: None)


def card(id_: str, kind: str, **fields: Any) -> dict[str, Any]:
    return {"id": id_, "kind": kind, **fields}


def payload(cards: list[dict[str, Any]], bundle: list[str]) -> dict[str, Any]:
    return {"report_run_id": "11", "allowed_documents": ALLOWED, "bundle_card_ids": bundle, "bundle_name": "SKT 영업이익",
            "canvas": {"canvas_id": 5, "last_seq": 9, "quarter": "2026년 1분기", "cards": cards, "links": []}}


BASE = [card("m1", "memo", text="SKT 영업이익\n왜 늘었나"), card("t1", "table", tableId=SKT, rows=[5], cols=[0]),
        card("d1", "doc", docId="17"), card("n1", "doc", docId=f"news:{ARTICLE}"),
        card("t9", "table", tableId=OUT, rows=[5], cols=[0])]


def test_scope_lists_tables_docs_news_of_bundle_only():
    scope = build_scope(CTX, payload(BASE, ["m1", "t1", "d1", "n1"]), SOURCES)

    assert scope.table_ids == {SKT: "t1"}
    assert scope.doc_versions == {"41": "d1"}
    assert scope.news_ids == {ARTICLE: "n1"}
    assert all(line["cardId"] != "t9" for line in scope.lines.values())


def test_compare_sources_tables_are_in_scope():
    cards = [card("m1", "memo", text="비교"), card("c1", "compare", sources=["t1", "t2"]),
             card("t1", "table", tableId=SKT, rows=[5], cols=[0]), card("t2", "table", tableId=KT, rows=[5], cols=[0])]
    scope = build_scope(CTX, payload(cards, ["m1", "c1", "t1", "t2"]), SOURCES)

    assert scope.table_ids == {SKT: "t1", KT: "t2"}


def test_lines_are_in_eok():
    scope = build_scope(CTX, payload(BASE, ["m1", "t1"]), SOURCES)

    [line] = [ln for ln in scope.lines.values() if ln["cardId"] == "t1"]
    assert line["unit"] == "억원"
    assert line["value"] == 10000.0


def test_companies_follow_cards_in_fixed_order():
    cards = [card("m1", "memo", text="a"), card("t2", "table", tableId=KT, rows=[5], cols=[0]),
             card("t1", "table", tableId=SKT, rows=[5], cols=[0])]
    scope = build_scope(CTX, payload(cards, ["m1", "t2", "t1"]), SOURCES)

    assert scope.companies == ["SKT", "KT"]


def test_ai_card_text_is_hidden_from_view():
    cards = [*BASE, card("s1", "summary", text="AI가 쓴 글", summaryRunId=3)]
    scope = build_scope(CTX, payload(cards, ["m1", "t1", "s1"]), SOURCES)

    view = {v["cardId"]: v for v in bundle_cards_view(scope)}
    assert view["s1"] == {"cardId": "s1", "kind": "summary"}
    assert view["t1"]["tableId"] == SKT
    assert "text" not in view["t1"]


def test_two_memos_are_both_given():
    cards = [*BASE, card("m2", "memo", text="둘째 질문")]
    scope = build_scope(CTX, payload(cards, ["m1", "t1", "m2"]), SOURCES)

    view = {v["cardId"]: v for v in bundle_cards_view(scope)}
    assert view["m1"]["text"] == "SKT 영업이익\n왜 늘었나"
    assert view["m2"]["text"] == "둘째 질문"
    assert scope.bundle.memo_ids == ["m1", "m2"]


def test_upload_doc_is_not_evidence():
    cards = [*BASE, card("u1", "doc", docId="18")]
    scope = build_scope(CTX, payload(cards, ["m1", "t1", "u1"]), SOURCES)

    assert "42" not in scope.doc_versions
    assert UPLOAD_DOC_WARNING in scope.warnings


def test_empty_evidence_expand_does_not_fail():
    scope = build_scope(CTX, payload(BASE, ["m1", "n1"]), SOURCES)

    assert scope.lines == {}
    assert NO_EVIDENCE_WARNING in scope.warnings
    assert scope.news_ids == {ARTICLE: "n1"}
