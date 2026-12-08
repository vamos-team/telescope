import json
from datetime import date

import pytest

from card_plan.models import Candidate, Pick
from card_plan.select import select

TABLE = Candidate(id="t1", kind="table", fields={"tableId": "A:D320000", "rows": [4], "cols": [0]},
                  title="SKT 2025Q3 공시 표", snippet="op_income 2025Q3 100" + "가" * 400,
                  published_date=date(2025, 11, 14), company="SKT", period="2025Q3")
NEWS = Candidate(id="n1", kind="news", fields={"articleId": "a1"}, title="SKT 해킹", snippet="유심",
                 published_date=date(2025, 5, 2), company="SKT")


def test_select_skips_llm_without_candidates():
    assert select(lambda *_: pytest.fail("불렀음"), "p", []) == []


def test_select_sends_news_as_candidates_without_fields():
    seen = {}

    def llm(messages, schema):
        seen["user"] = json.loads(messages[-1]["content"])
        return {"picks": [{"id": "t1", "reason": "영업이익 감소를 보여 준다"}, {"id": "n1", "reason": "해킹 경위"}]}

    out = select(llm, "p", [TABLE, NEWS])
    assert seen["user"]["candidates"] == [
        {"id": "t1", "kind": "table", "title": TABLE.title, "snippet": TABLE.snippet[:300], "published_date": "2025-11-14"},
        {"id": "n1", "kind": "news", "title": "SKT 해킹", "snippet": "유심", "published_date": "2025-05-02"}]
    assert set(seen["user"]) == {"prompt", "candidates"} and seen["user"]["prompt"] == "p"
    assert out == [Pick(id="t1", reason="영업이익 감소를 보여 준다"), Pick(id="n1", reason="해킹 경위")]
