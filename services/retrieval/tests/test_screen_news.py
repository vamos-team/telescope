"""화면용 뉴스 조회(#611, docs/ai/api-spec.md 3.9)."""
import duckdb
import pytest

from tests.conftest import VERSION
from tests.xbrl_fixture import SHARED, SHARED_ALIAS


def _search(api, **body):
    return api.post("/internal/v1/news/search", json={"dataVersion": VERSION, **body})


def _ids(res):
    return [d["doc"]["id"].removeprefix("news:") for d in res.json()["data"]]


def test_search_without_query_lists_all_latest_first(api) -> None:
    res = _search(api)
    assert res.status_code == 200
    body = res.json()
    assert _ids(res) == ["a2", SHARED, "a4", "a3", "a1"] and body["total"] == 5
    assert body["dataset"] == {"dataVersionId": 1}
    shared = body["data"][1]
    assert shared["doc"] == {
        "id": f"news:{SHARED}", "kind": "news", "company": "3사", "title": "통신 요금 인하", "publisher": "방송사",
        "date": "2025-07-01", "summary": "요금 경쟁", "figures": [], "url": "https://news.google.example/1",
        "tags": [], "uploaded": False, "img": "https://img.example/1.jpg"}
    # 발행 시각은 UTC로 저장돼 있고, 발행일은 KST 기준이라 하루 뒤일 수 있다
    assert shared["publishedAt"] == "2025-06-30T16:00:00Z" and shared["hasBody"] is True and shared["why"] == ""
    assert body["data"][0]["doc"]["url"] == "https://news.example/a2" and body["data"][0]["hasBody"] is False


def test_company_in_query_becomes_filter_and_words_search_body(api) -> None:
    res = _search(api, q="kt 임원")
    assert _ids(res) == [SHARED]
    assert res.json()["data"][0]["why"] == "회사 KT · 본문: 임원"
    assert res.json()["data"][0]["doc"]["company"] == "KT"   # 여러 회사 기사는 검색한 회사로 보인다


def test_all_words_must_match(api) -> None:
    assert _ids(_search(api, q="해킹 유심")) == ["a1"]
    assert _search(api, q="해킹 유심").json()["data"][0]["why"] == "제목: 해킹 · 제목: 유심"
    assert _ids(_search(api, q="해킹 없는낱말")) == []


def test_company_filter_and_as_of_date(api) -> None:
    assert _ids(_search(api, q="해킹", company=["SKT"])) == ["a2", "a1"]
    res = _search(api, q="해킹", company=["SKT"], asOfDate="2025-09-30")
    assert _ids(res) == ["a1"] and res.json()["total"] == 1
    assert _ids(_search(api, company=["SKT"], q="kt")) == [SHARED]   # 목록 회사와 검색어 회사를 모두 만족
    assert _ids(_search(api, company=["LGU+"])) == []


def test_period_publisher_group_and_paging(api) -> None:
    assert _ids(_search(api, **{"from": "2025-06-01", "to": "2025-07-01"})) == [SHARED, "a4"]
    assert _ids(_search(api, publisherGroups=["broadcast"])) == [SHARED]
    res = _search(api, limit=2, offset=1)
    assert _ids(res) == [SHARED, "a4"] and res.json()["total"] == 5


def test_words_are_literal(api) -> None:
    assert _ids(_search(api, q="100%")) == ["a4"]
    assert _ids(_search(api, q="_")) == ["a4"]


@pytest.mark.parametrize("body", [
    {"company": ["SK브로드밴드"]}, {"limit": 0}, {"limit": 101}, {"offset": -1},
    {"publisherGroups": ["blog"]}, {"q": "x" * 201}, {"unknown": 1},
])
def test_bad_search_requests_are_rejected(api, body) -> None:
    assert _search(api, **body).status_code == 422


def test_too_many_words_is_invalid_query(api) -> None:
    res = _search(api, q=" ".join(f"w{i}" for i in range(11)))
    assert res.status_code == 422 and res.json()["code"] == "INVALID_QUERY"


def _article(api, article_id, **body):
    return api.post(f"/internal/v1/news/articles/{article_id}", json={"dataVersion": VERSION, **body})


def test_article_returns_all_fields(api) -> None:
    res = _article(api, SHARED)
    assert res.status_code == 200
    body = res.json()
    assert body["doc"]["id"] == f"news:{SHARED}" and body["doc"]["company"] == "3사"
    assert body["bodyText"] == "두 회사가 임원 인사를 냈다" and body["author"] == "기자"
    assert body["publishedAt"] == "2025-06-30T16:00:00Z" and body["modifiedAt"] is None
    assert body["naverLink"] == "https://n.news.example/1" and body["googleLink"] == "https://news.google.example/1"
    assert body["pageStatus"] == "none"
    assert body["corps"] == [{"corpCode": "00159023", "queries": ["SKT"]},
                             {"corpCode": "00190321", "queries": ["KT", "요금"]}]
    assert body["sources"] == [{"source": "naver", "query": "SKT", "rawFile": "raw/news/1.json", "rawIndex": 0,
                                "titleRaw": "통신 요금 인하", "pubRaw": "Tue, 01 Jul 2025 01:00:00 +0900",
                                "collectedAt": "2025-07-01T00:00:00Z"}]
    assert body["dataset"] == {"dataVersionId": 1}


def test_article_found_by_alias_answers_new_id(api) -> None:
    res = _article(api, SHARED_ALIAS)
    assert res.status_code == 200 and res.json()["doc"]["id"] == f"news:{SHARED}"


@pytest.mark.parametrize("article_id,body", [
    (SHARED, {"asOfDate": "2025-06-30"}),      # 발행일(KST 7/1)이 기준 시점 뒤
    (SHARED_ALIAS, {"asOfDate": "2025-06-30"}),
    ("ffffffffffffffff", {}),
    ("a1", {}),                                 # 적재가 만드는 ID 모양이 아니다
])
def test_missing_or_late_article_is_not_found(api, article_id, body) -> None:
    res = _article(api, article_id, **body)
    assert res.status_code == 404 and res.json()["code"] == "NEWS_NOT_FOUND"


def test_version_without_news_schema_is_unavailable(api, data_root) -> None:
    path = data_root / "no-news.duckdb"
    if not path.exists():
        con = duckdb.connect(str(path))
        con.execute("CREATE TABLE t (x INTEGER)")
        con.close()
    version = {"id": 99, "duckdbPath": "no-news.duckdb"}
    res = api.post("/internal/v1/news/search", json={"dataVersion": version})
    assert res.status_code == 422 and res.json()["code"] == "NEWS_UNAVAILABLE"
    res = api.post(f"/internal/v1/news/articles/{SHARED}", json={"dataVersion": version})
    assert res.status_code == 422 and res.json()["code"] == "NEWS_UNAVAILABLE"


def test_news_needs_internal_key(api) -> None:
    res = api.post("/internal/v1/news/search", json={"dataVersion": VERSION}, headers={"X-Internal-Api-Key": "x"})
    assert res.status_code == 401
