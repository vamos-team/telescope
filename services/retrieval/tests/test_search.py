"""공시 표 검색(api-spec 4.1)."""
from datetime import date

from finance import xbrl
from finance.search import TableIndex, parse_question, search_tables
from tests.conftest import VERSION


def test_parse_question_splits_companies_and_words() -> None:
    assert parse_question("SKT와 LG U+ 영업이익 추이는?") == (["SKT", "LGU+"], ["영업이익"])
    assert parse_question("kt 감가 비교") == (["KT"], ["감가"])


def _index(cur) -> TableIndex:
    return TableIndex(cur, xbrl.same_matches(cur))


def test_direct_label_match_groups_rows_by_table(cur) -> None:
    hits = search_tables(_index(cur), "영업이익")
    assert hits and all(h["hits"][0]["label"] == "영업이익(손실)" for h in hits)
    first = hits[0]
    assert set(first) == {"tableId", "company", "title", "basis", "period", "unit", "score", "hits"}
    assert first["hits"][0]["why"] == "직접 일치"


def test_concept_dictionary_expands_alias(cur) -> None:
    hits = search_tables(_index(cur), "SKT 매출")      # '매출'은 지표 rev의 별칭 → 표준 개념 Revenue 행
    rows = {(h["tableId"], x["label"], x["why"]) for h in hits for x in h["hits"]}
    assert ("20260318000001:D320000", "영업수익", "대응: 매출(영업수익)") in rows
    assert all(h["company"] == "SKT" for h in hits)


def test_company_filter_and_as_of(cur) -> None:
    assert {h["company"] for h in search_tables(_index(cur), "KT 영업수익")} == {"KT"}
    before = search_tables(_index(cur), "영업수익", as_of=date(2026, 3, 31))
    assert "20260515000001:D320000" not in {h["tableId"] for h in before}


def test_http_search_endpoint(api) -> None:
    res = api.post("/internal/v1/filings/search", json={"dataVersion": VERSION, "q": "자산총계"})
    assert res.status_code == 200
    body = res.json()
    assert body["data"][0]["hits"][0]["label"] == "자산총계"
    assert api.post("/internal/v1/filings/search", json={"dataVersion": VERSION, "q": ""}).status_code == 422
