"""보고서 확인 규칙(#831, docs/ai/agent-report.md 7장). 틀린 곳은 "{블록 id}: {이유}"로 돌려준다."""

from __future__ import annotations

from datetime import date
from typing import Any

from report.loop import Draft
from report.verify import verify
from tests.test_report_fill import scope

AS_OF = date(2026, 3, 31)
TABLE = {"id": "b2", "type": "table", "evidenceNo": 1, "cardId": "t1", "rows": [5], "cols": [0, 1],
         "filled": {"tableId": "T", "unit": "억원", "rceptDate": "2026-03-18", "header": ["2025Q4", "2024Q4"],
                    "rows": [{"r": 5, "label": "영업이익", "values": [10732.0, 10000.0]}]}}
CALC = {"id": "b3", "type": "calc", "evidenceNo": 2, "op": "growth", "inputs": [],
        "filled": {"value": 7.3, "display": "+7.3%", "inputs": []}}


def check(*blocks: dict[str, Any], title: str = "영업이익이 늘었다", lead: str = "요약", sections: int = 1) -> list[str]:
    sec = [{"heading": f"장{i}", "blocks": list(blocks) if i == 0 else []} for i in range(sections)]
    draft = Draft(title=title, lead=lead, sections=[{"heading": s["heading"], "blocks": []} for s in sec])
    return verify(draft, sec, scope(), AS_OF)


def text(t: str, id_: str = "b1") -> dict[str, Any]:
    return {"id": id_, "type": "text", "text": t}


def test_numbers_from_blocks_pass():
    assert check(text("영업이익은 1조 732억원으로 7.3% 늘었다 [[b2]] [[b3]]."), TABLE, CALC) == []
    assert check(text("2025Q4 영업이익 10,732억원 [[b2]]."), TABLE) == []


def test_number_in_text_must_come_from_blocks():
    assert check(text("영업이익이 1,234억원 늘었다 [[b2]]."), TABLE) == ["b1: 블록에 없는 숫자 1,234억원"]


def test_number_in_title_and_lead_is_checked():
    assert check(TABLE, title="영업이익 9,999억원") == ["title: 블록에 없는 숫자 9,999억원"]
    assert check(TABLE, lead="영업이익 8,888억원") == ["lead: 블록에 없는 숫자 8,888억원"]


def test_unknown_ref_is_a_problem():
    assert check(text("근거 [[b9]]"), TABLE) == ["b1: 없는 블록을 가리킵니다: [[b9]]"]


def test_late_document_is_a_problem():
    late = {"id": "b4", "type": "quote", "evidenceNo": 1, "cardId": "d1",
            "filled": {"documentVersionId": "41", "publishedDate": "2026-04-02", "before": "", "match": "x", "after": ""}}
    late_table = {**TABLE, "filled": {**TABLE["filled"], "rceptDate": "2026-05-15"}}
    assert check(late) == ["b4: 기준 시점 뒤 자료입니다"]
    assert check(late_table) == ["b2: 기준 시점 뒤 자료입니다"]


def test_section_and_block_limits():
    assert "장은 6개까지입니다" in check(sections=7)
    many = [text("글", f"b{i}") for i in range(25)]
    assert "블록은 24개까지입니다" in check(*many)


def test_chart_limit():
    chart = {"type": "chart", "filled": {"cites": []}}
    assert check(*[{**chart, "id": f"c{i}", "evidenceNo": i} for i in range(3)]) == ["차트는 2개까지입니다"]


def test_title_longer_than_45_is_a_problem():
    assert check(TABLE, title="가" * 46) == ["title: 제목은 45자 이내로 보고서 결론을 요약합니다"]
    assert check(TABLE, title="가" * 45) == []


def test_title_equal_to_memo_is_a_problem():
    assert check(TABLE, title=" 질문 ") == ["title: 메모를 옮기지 말고 보고서 결론을 요약한 제목을 씁니다"]


def test_short_conclusion_title_passes():
    assert check(TABLE, title="SKT 2025Q4 영업이익 1조 732억원, 매출 감소가 주된 원인") == []


def test_text_with_whole_eok_calc_display_passes():
    diff = {"id": "b4", "type": "calc", "evidenceNo": 2, "op": "diff", "inputs": [],
            "filled": {"value": -7501.9, "display": "-7,502억원", "inputs": []}}
    assert check(text("영업이익은 7,502억원 줄었다 [[b4]]."), TABLE, diff) == []
