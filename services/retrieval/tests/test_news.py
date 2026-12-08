from datetime import date

import pytest

from errors import InvalidQuery
from stores.duckdb.news import search_news

SKT = "00159023"
LATE = date(2026, 12, 31)


def _ids(out):
    return [a["article_id"] for a in out]


def test_search_news_filters_company_and_as_of(cur):
    out = search_news(cur, SKT, ["해킹"], as_of=date(2025, 9, 30))
    assert _ids(out) == ["a1"]  # a2는 기준 시점 뒤, a3은 KT
    assert out[0]["cite"] == "[news:a1]" and out[0]["published_date"] == "2025-05-02"
    assert out[0]["description"] == "개인정보 유출" and out[0]["matched"] == 1


def test_search_news_orders_by_match_count_then_latest(cur):
    assert _ids(search_news(cur, SKT, ["해킹", "영업이익"], as_of=LATE)) == ["a2", "a1"]


def test_search_news_date_from_and_limit(cur):
    assert _ids(search_news(cur, SKT, ["해킹"], as_of=LATE, date_from=date(2025, 6, 1))) == ["a2"]
    assert len(search_news(cur, SKT, ["해킹"], as_of=LATE, limit=1)) == 1


def test_search_news_keyword_is_literal(cur):
    assert _ids(search_news(cur, SKT, ["100%"], as_of=LATE)) == ["a4"]
    assert _ids(search_news(cur, SKT, ["_"], as_of=LATE)) == ["a4"]  # LIKE였다면 전부 맞는다
    assert search_news(cur, SKT, ["'"], as_of=LATE) == []


def test_search_news_rejects_empty_keywords(cur):
    with pytest.raises(InvalidQuery):
        search_news(cur, SKT, [" "], as_of=LATE)
