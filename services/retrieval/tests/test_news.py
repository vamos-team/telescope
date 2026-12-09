from datetime import date

import duckdb
import pytest

from errors import InvalidQuery, NewsUnavailable
from stores.duckdb.news import articles_by_ids, search_news
from tests.xbrl_fixture import SHARED, SHARED_ALIAS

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


def test_search_news_empty_keywords_lists_recent_first(cur):
    assert _ids(search_news(cur, SKT, [], as_of=LATE)) == ["a2", "1111111111111111", "a4", "a1"]
    assert _ids(search_news(cur, SKT, [" "], as_of=date(2025, 9, 30))) == ["1111111111111111", "a4", "a1"]
    assert _ids(search_news(cur, SKT, [], as_of=LATE, limit=2)) == ["a2", "1111111111111111"]


def test_search_news_rejects_too_many_keywords(cur):
    with pytest.raises(InvalidQuery):
        search_news(cur, SKT, [f"w{i}" for i in range(11)], as_of=LATE)


def test_articles_by_ids_resolves_alias_and_reports_missing(cur):
    out, missing = articles_by_ids(cur, ["a1", SHARED_ALIAS, SHARED, "a2", "none"], as_of=date(2025, 9, 30))
    assert [a["article_id"] for a in out] == ["a1", SHARED]  # 별칭과 새 ID는 같은 기사라 한 번만
    assert missing == ["a2", "none"]  # a2는 기준 시점 뒤
    shared = out[1]
    assert shared["corp_codes"] == ["00159023", "00190321"] and shared["cite"] == f"[news:{SHARED}]"
    assert shared["body_text"] == "두 회사가 임원 인사를 냈다" and shared["published_date"] == "2025-07-01"
    assert out[0]["title"] == "SKT 해킹 사고 유심 교체" and out[0]["body_text"] is None
    # 요청한 ID가 새 ID와 달라도 어느 요청이 어느 기사로 풀렸는지 남는다
    assert out[0]["requested_ids"] == ["a1"] and shared["requested_ids"] == [SHARED_ALIAS, SHARED]


def test_articles_by_ids_validates_input(cur):
    with pytest.raises(InvalidQuery):
        articles_by_ids(cur, [" "], as_of=LATE)
    with pytest.raises(InvalidQuery):
        articles_by_ids(cur, [f"a{i}" for i in range(51)], as_of=LATE)


def test_articles_by_ids_without_news_schema_is_unavailable(tmp_path):
    con = duckdb.connect(str(tmp_path / "empty.duckdb"))
    with pytest.raises(NewsUnavailable):
        articles_by_ids(con.cursor(), ["a1"], as_of=LATE)
    con.close()
