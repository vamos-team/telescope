"""보고서 블록 채우기(#831, ai-contract 2.21 블록 표). 숫자 칸(`filled`)은 코드가 채우고, 범위 밖·없는 자리는 틀린 곳이다."""

from __future__ import annotations

from datetime import date
from typing import Any

from job_shell.jobs.pipeline import DataVersionScope, JobContext
from report.bundles import bundle_of
from report.fill import fill_blocks
from report.loop import Draft
from report.scope import Scope

CTX = JobContext(job_id="r1", as_of_date=date(2026, 3, 31), allowed_document_version_ids=frozenset({"41"}),
                 data_version=DataVersionScope(id=3, duckdb_path="x"))
SKT = "20260318000532:D320000"
ARTICLE = "0123456789abcdef"
CARDS = [{"id": "m1", "kind": "memo", "text": "질문"},
         {"id": "t1", "kind": "table", "tableId": SKT, "rows": [5, 6], "cols": [0, 1]},
         {"id": "d1", "kind": "doc", "docId": "17", "title": "SKT 4Q25 IR"},
         {"id": "n1", "kind": "doc", "docId": f"news:{ARTICLE}"}]
DOC = {"document_id": "17", "document_version_id": "41", "doc_version": "ir:00159023:2025Q4@a", "company": "SKT",
       "published_date": "2026-02-10"}
TABLE = {"table_id": SKT, "company": "SKT", "rcept_date": "2026-03-18", "unit": "원",
         "cols": [{"c": 0, "name": "2025Q4"}, {"c": 1, "name": "2024Q4"}],
         "rows": [{"r": 5, "label": "영업이익", "values": [1_073_200_000_000.0, 1_000_000_000_000.0]},
                  {"r": 6, "label": "영업이익률", "values": [6.3, 6.0]}], "total_rows": 2}
UNIT_TEXT = "4분기 영업이익은   전년보다\n증가했다. 무선 가입자가 늘었다."


def line(row: int, col: int, value: float) -> dict[str, Any]:
    cite = f"[{SKT}#r{row}c{col}]"
    return {cite: {"cite": cite, "cardId": "t1", "row": row, "col": col, "value": value, "unit": "억원",
                   "label": "영업이익", "period": "2025Q4" if col == 0 else "2024Q4", "company": "SKT", "source": "공시"}}


def scope() -> Scope:
    bundle = bundle_of({"cards": CARDS}, [c["id"] for c in CARDS], "질문")
    return Scope(bundle=bundle, cards={c["id"]: c for c in CARDS}, table_ids={SKT: "t1"}, doc_versions={"41": "d1"},
                 documents={"41": DOC}, news_ids={ARTICLE: "n1"}, lines={**line(5, 0, 10732.0), **line(5, 1, 10000.0)},
                 chart_options=[{"id": "op:SKT:q:consolidated", "name": "SKT 분기 영업이익", "args": {}, "span": None}],
                 companies=["SKT"])


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def call(self, ctx: JobContext, tool: str, args: dict[str, Any], **_: Any) -> dict[str, Any]:
        self.calls.append((tool, args))
        if tool == "get_filing_table":
            return TABLE
        if tool == "get_document_unit":
            return {"unit_id": args["unit_id"], "title": "4쪽", "page": 4, "text": UNIT_TEXT, "truncated": False,
                    "next_start_char": None}
        raise AssertionError(tool)


def fill(*blocks: dict[str, Any], client: FakeClient | None = None):
    draft = Draft(title="t", lead="l", sections=[{"heading": "장", "blocks": list(blocks)}])
    return fill_blocks(CTX, draft, scope(), client or FakeClient(), charts=None)


def test_table_block_is_filled_in_eok_with_rcept_date():
    sections, problems = fill({"id": "b2", "type": "table", "cardId": "t1", "rows": [5], "cols": [0, 1],
                               "highlight": [{"r": 5, "c": 0}], "caption": "영업이익"})

    assert problems == []
    block = sections[0]["blocks"][0]
    assert block["evidenceNo"] == 1
    assert block["filled"] == {"tableId": SKT, "unit": "억원", "rceptDate": "2026-03-18",
                               "header": ["2025Q4", "2024Q4"],
                               "rows": [{"r": 5, "label": "영업이익", "values": [10732.0, 10000.0]}]}


def test_table_row_out_of_range_is_a_problem():
    _, problems = fill({"id": "b2", "type": "table", "cardId": "t1", "rows": [99], "cols": [0]})
    assert problems == ["b2: 표에 행 99가 없습니다"]


def test_table_card_outside_bundle_is_a_problem():
    _, problems = fill({"id": "b2", "type": "table", "cardId": "t9", "rows": [5], "cols": [0]})
    assert problems == ["b2: 묶음의 표 카드가 아닙니다: t9"]


def test_quote_phrase_must_match_after_space_folding():
    sections, problems = fill({"id": "b3", "type": "quote", "cardId": "d1", "unitId": "p4",
                               "phrase": "영업이익은 전년보다 증가했다"})
    assert problems == []
    filled = sections[0]["blocks"][0]["filled"]
    assert filled["match"] == "영업이익은 전년보다 증가했다"
    assert filled["before"] == "4분기 "
    assert filled["after"].startswith(". 무선")
    assert filled["documentVersionId"] == "41" and filled["publishedDate"] == "2026-02-10"

    _, problems = fill({"id": "b3", "type": "quote", "cardId": "d1", "unitId": "p4", "phrase": "영업익 증가"})
    assert problems == ["b3: 원문에 그 구절이 없습니다: 영업익 증가"]


def test_quote_on_news_card_is_a_problem():
    _, problems = fill({"id": "b4", "type": "quote", "cardId": "n1", "unitId": "p1", "phrase": "x"})
    assert problems == ["b4: 뉴스 카드는 원문 인용을 할 수 없습니다"]


def test_chart_not_in_options_is_a_problem():
    _, problems = fill({"id": "b5", "type": "chart", "chartId": "op:KT:q:consolidated"})
    assert problems == ["b5: 차트 목록에 없는 차트입니다: op:KT:q:consolidated"]


def test_calc_inputs_must_be_bundle_table_cells():
    sections, problems = fill({"id": "b6", "type": "calc", "op": "growth",
                               "inputs": [{"cardId": "t1", "r": 5, "c": 0}, {"cardId": "t1", "r": 5, "c": 1}]})
    assert problems == []
    filled = sections[0]["blocks"][0]["filled"]
    assert (filled["value"], filled["display"]) == (7.3, "+7.3%")
    assert filled["inputs"][0] == {"label": "영업이익", "period": "2025Q4", "value": 10732.0, "display": "1조 732억원"}

    _, problems = fill({"id": "b6", "type": "calc", "op": "diff",
                        "inputs": [{"cardId": "t1", "r": 5, "c": 0}, {"cardId": "d1", "r": 1, "c": 0}]})
    assert problems == ["b6: 계산 값은 묶음 표 카드의 셀이어야 합니다: d1 행 1 열 0"]


def test_evidence_numbers_follow_block_order_and_ids_are_unique():
    sections, problems = fill({"id": "b1", "type": "text", "text": "글"},
                              {"id": "b2", "type": "table", "cardId": "t1", "rows": [5], "cols": [0]},
                              {"id": "b2", "type": "note", "text": "중복"},
                              {"id": "b3", "type": "calc", "op": "ratio",
                               "inputs": [{"cardId": "t1", "r": 5, "c": 1}, {"cardId": "t1", "r": 5, "c": 0}]})
    assert problems == ["b2: 블록 id가 겹칩니다"]
    numbers = [b.get("evidenceNo") for b in sections[0]["blocks"]]
    assert numbers == [None, 1, None, 2]


def test_quote_title_is_document_name_not_version_key():
    from summary.documents import public_title

    s = scope()
    s.cards["d1"] = {k: v for k, v in s.cards["d1"].items() if k != "title"}
    draft = Draft(title="t", lead="l", sections=[{"heading": "장", "blocks": [
        {"id": "b3", "type": "quote", "cardId": "d1", "unitId": "p4", "phrase": "영업이익은 전년보다 증가했다"}]}])
    sections, problems = fill_blocks(CTX, draft, s, FakeClient(), charts=None)
    assert problems == []
    title = sections[0]["blocks"][0]["filled"]["title"]
    assert title == public_title(s.cards["d1"], DOC)
    assert title != DOC["doc_version"]


def test_quote_title_of_non_ir_document_is_empty_not_generic():
    s = scope()
    s.cards["d1"] = {k: v for k, v in s.cards["d1"].items() if k != "title"}
    s.documents["41"] = {**DOC, "doc_version": "dart:20260318000532@89c6b70b5bc04b24"}
    draft = Draft(title="t", lead="l", sections=[{"heading": "장", "blocks": [
        {"id": "b3", "type": "quote", "cardId": "d1", "unitId": "p4", "phrase": "영업이익은 전년보다 증가했다"}]}])
    sections, problems = fill_blocks(CTX, draft, s, FakeClient(), charts=None)
    assert problems == []
    assert sections[0]["blocks"][0]["filled"]["title"] is None
