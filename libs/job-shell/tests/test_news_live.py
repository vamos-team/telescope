"""네이버 뉴스 실시간 검색·기사 고르기 내부 경로(#686·#687). 계약: docs/backend/ai-contract.md 2.21.

수집기 코드(ingestion-worker `collectors`·`parsers`)는 이 저장소 테스트 환경에 없으므로 가짜 모듈을 끼워 확인한다."""

import sys
import types
import urllib.error

import pytest

from conftest import HEADERS

NEWS = "/internal/v1/news"
CORPS = {"00159023": {"short": "SKT"}, "00190321": {"short": "KT"}}


class NaverNewsError(Exception):
    pass


@pytest.fixture
def fake_collectors(monkeypatch):
    """`collectors.naver_news`·`collectors.news_live`·`parsers.news`를 가짜로 끼운다. 호출 기록과 동작을 바꿀 수 있다."""
    state = {"creds": ("id", "key"), "search_error": None, "pin_error": None, "thumbnails_error": None, "calls": [],
             "dates": ["2026-12-09"], "selected": {"0123456789abcdef": "2025-04-22"},
             "images": {"https://news.example/1": "https://img.example/1.jpg"}}

    naver_news = types.ModuleType("collectors.naver_news")
    naver_news.NaverNewsError = NaverNewsError
    naver_news.credentials = lambda: state["creds"]

    news_live = types.ModuleType("collectors.news_live")

    def search(query, corp_code=None, display=30, sort="date"):
        state["calls"].append(("search", query, corp_code, display, sort))
        if state["search_error"]:
            raise state["search_error"]
        return [{"id": f"news:{n:016x}", "kind": "news", "company": "SKT", "title": f"기사 {n}", "publisher": "언론사",
                 "date": day, "publishedAt": None, "summary": "요약", "figures": [],
                 "url": f"https://news.example/{n}", "tags": [], "raw": {"title": f"기사 {n}", "originallink": f"https://news.example/{n}"}}
                for n, day in enumerate(state["dates"])]

    def pin(item, corp_code, query="", *, raw_dir):
        state["calls"].append(("pin", item, corp_code, query, str(raw_dir)))
        if state["pin_error"]:
            raise state["pin_error"]
        return {"articleId": "0123456789abcdef", "selectedFile": "news_selected/0123456789abcdef.json", "page": "saved",
                "publishedDate": state["selected"].get("0123456789abcdef")}  # 수집기가 고를 때 고정한 발행일(#761)

    def thumbnails(urls, raw_dir):
        state["calls"].append(("thumbnails", list(urls), str(raw_dir)))
        if state["thumbnails_error"]:
            raise state["thumbnails_error"]
        return {u: state["images"].get(u) for u in urls}

    news_live.search, news_live.pin, news_live.thumbnails = search, pin, thumbnails

    loaders = types.ModuleType("loaders")
    news_loader = types.ModuleType("loaders.news")

    def selected_articles(raw_dir, article_ids, as_of=None):
        state["calls"].append(("lookup", str(raw_dir), list(article_ids), as_of))
        found, missing = [], []
        for aid in article_ids:
            day = state["selected"].get(aid)
            if day is None or (as_of is not None and day > as_of.isoformat()):
                missing.append(aid)
            else:
                found.append({"article_id": aid, "title": "기사", "publisher": "전자신문", "published_date": day,
                              "url": "https://news.example/1", "description": "요약", "body_text": None,
                              "corp_codes": ["00159023"], "cite": f"[news:{aid}]", "requested_ids": [aid]})
        return found, missing

    news_loader.selected_articles = selected_articles
    loaders.news = news_loader
    collectors = types.ModuleType("collectors")
    collectors.naver_news, collectors.news_live = naver_news, news_live
    parsers = types.ModuleType("parsers")
    news_parser = types.ModuleType("parsers.news")
    news_parser.sources = lambda: {"corps": CORPS}
    parsers.news = news_parser
    for name, module in {"collectors": collectors, "collectors.naver_news": naver_news,
                         "collectors.news_live": news_live, "parsers": parsers, "parsers.news": news_parser,
                         "loaders": loaders, "loaders.news": news_loader}.items():
        monkeypatch.setitem(sys.modules, name, module)
    return state


def test_live_search_returns_cards_with_the_naver_item_for_pinning(make_client, fake_collectors):
    client = make_client(lambda ctx, payload: {})
    res = client.post(f"{NEWS}/live-search", json={"query": "  요금 인하 ", "corpCode": "00159023"}, headers=HEADERS)

    assert res.status_code == 200
    item = res.json()["items"][0]
    assert item["id"] == "news:0000000000000000" and item["kind"] == "news"
    assert "raw" not in item and item["item"] == {"title": "기사 0", "originallink": "https://news.example/0"}
    assert fake_collectors["calls"] == [("search", "요금 인하", "00159023", 30, "date")]  # 정렬 기본은 최신순


def test_live_search_passes_the_sort_and_keeps_only_articles_on_or_before_the_as_of_date(make_client, fake_collectors):
    client = make_client(lambda ctx, payload: {})
    fake_collectors["dates"] = ["2025-04-22", "2025-06-30", "2025-07-01", "", "날짜 아님"]

    res = client.post(f"{NEWS}/live-search", json={"query": "유심 해킹", "corpCode": "00159023", "sort": "sim",
                                                   "asOfDate": "2025-06-30"}, headers=HEADERS)

    assert res.status_code == 200
    # 기준 시점 당일까지만, 발행일을 알 수 없는 기사는 뺀다
    assert [i["date"] for i in res.json()["items"]] == ["2025-04-22", "2025-06-30"]
    assert fake_collectors["calls"] == [("search", "유심 해킹", "00159023", 30, "sim")]

    # 기준 시점이 없으면(사용자 실시간 검색) 거르지 않는다
    res = client.post(f"{NEWS}/live-search", json={"query": "유심 해킹", "corpCode": "00159023", "sort": "sim"},
                      headers=HEADERS)
    assert len(res.json()["items"]) == 5


@pytest.mark.parametrize("body", [
    {"query": " ", "corpCode": "00159023"},
    {"query": "가" * 101, "corpCode": "00159023"},
    {"query": "요금", "corpCode": "SKT"},
    {"query": "요금", "corpCode": "00159023", "display": 51},
    {"query": "요금", "corpCode": "00159023", "sort": "relevance"},
    {"query": "요금", "corpCode": "00159023", "asOfDate": "2025-13-01"},
])
def test_invalid_live_search_requests_are_rejected(make_client, fake_collectors, body):
    client = make_client(lambda ctx, payload: {})
    assert client.post(f"{NEWS}/live-search", json=body, headers=HEADERS).status_code == 422


def test_live_search_explains_unknown_company_missing_key_and_naver_failure(make_client, fake_collectors):
    client = make_client(lambda ctx, payload: {})
    assert client.post(f"{NEWS}/live-search", json={"query": "요금", "corpCode": "00000000"},
                       headers=HEADERS).status_code == 422

    fake_collectors["creds"] = None
    res = client.post(f"{NEWS}/live-search", json={"query": "요금", "corpCode": "00190321"}, headers=HEADERS)
    assert res.status_code == 503 and "네이버 뉴스 키" in res.json()["detail"]

    fake_collectors["creds"] = ("id", "key")
    fake_collectors["search_error"] = urllib.error.URLError("timeout")
    assert client.post(f"{NEWS}/live-search", json={"query": "요금", "corpCode": "00190321"},
                       headers=HEADERS).status_code == 502


def test_pin_saves_into_the_datasync_raw_folder(make_client, fake_collectors, tmp_path):
    client = make_client(lambda ctx, payload: {}, datasync_data_dir=str(tmp_path))
    item = {"title": "기사", "originallink": "https://news.example/1"}

    res = client.post(f"{NEWS}/pins", json={"corpCode": "00159023", "query": "요금", "item": item}, headers=HEADERS)

    assert res.status_code == 200
    assert res.json() == {"articleId": "0123456789abcdef", "selectedFile": "news_selected/0123456789abcdef.json",
                          "page": "saved", "publishedDate": "2025-04-22"}  # 수집기가 고정한 발행일을 그대로 전한다(#758·#761)
    assert fake_collectors["calls"] == [("pin", item, "00159023", "요금", str(tmp_path / "raw"))]  # 발행일을 다시 계산하지 않는다


def test_pin_rejects_bad_items_and_reports_save_failures(make_client, fake_collectors, tmp_path):
    client = make_client(lambda ctx, payload: {}, datasync_data_dir=str(tmp_path))
    fake_collectors["pin_error"] = ValueError("목록 언론사 기사가 아닙니다")
    res = client.post(f"{NEWS}/pins", json={"corpCode": "00159023", "item": {"originallink": "https://x/1"}},
                      headers=HEADERS)
    assert res.status_code == 422 and res.json()["detail"] == "목록 언론사 기사가 아닙니다"

    fake_collectors["pin_error"] = OSError("disk")
    assert client.post(f"{NEWS}/pins", json={"corpCode": "00159023", "item": {"originallink": "https://x/1"}},
                       headers=HEADERS).status_code == 502


@pytest.mark.parametrize("item", [
    {"title": {"bad": 1}, "originallink": "https://news.example/1"},
    {"title": "기사", "originallink": ["https://news.example/1"]},
    {"raw": {"title": "기사", "pubDate": 20261209, "originallink": "https://news.example/1"}},
    {"raw": "https://news.example/1"},
])
def test_pin_rejects_items_whose_text_fields_are_not_text_before_saving(make_client, fake_collectors, tmp_path, item):
    client = make_client(lambda ctx, payload: {}, datasync_data_dir=str(tmp_path))

    res = client.post(f"{NEWS}/pins", json={"corpCode": "00159023", "item": item}, headers=HEADERS)

    assert res.status_code == 422
    assert fake_collectors["calls"] == []  # 수집기(저장)까지 가지 않는다
    assert not (tmp_path / "raw").exists()


def test_pin_keeps_accepting_naver_items_and_raw_wrappers(make_client, fake_collectors, tmp_path):
    client = make_client(lambda ctx, payload: {}, datasync_data_dir=str(tmp_path))
    naver = {"title": "<b>요금</b> 기사", "originallink": "https://news.example/1", "link": "https://n.news.naver.com/1",
             "description": "설명", "pubDate": "Wed, 09 Dec 2026 09:00:00 +0900"}

    for item in (naver, {"raw": naver}):
        res = client.post(f"{NEWS}/pins", json={"corpCode": "00159023", "item": item}, headers=HEADERS)
        assert res.status_code == 200


def test_pin_reports_null_when_the_published_date_is_unknown(make_client, fake_collectors, tmp_path):
    client = make_client(lambda ctx, payload: {}, datasync_data_dir=str(tmp_path))
    fake_collectors["selected"] = {}
    res = client.post(f"{NEWS}/pins", json={"corpCode": "00159023", "item": {"originallink": "https://news.example/1"}},
                      headers=HEADERS)
    assert res.status_code == 200 and res.json()["publishedDate"] is None


def test_live_thumbnails_returns_image_per_url_and_dedupes(make_client, fake_collectors, tmp_path):
    client = make_client(lambda ctx, payload: {}, datasync_data_dir=str(tmp_path))
    urls = ["https://news.example/1", "https://news.example/2", "https://news.example/1"]

    res = client.post(f"{NEWS}/live-thumbnails", json={"urls": urls}, headers=HEADERS)

    assert res.status_code == 200
    # 요청 순서를 지키고 같은 주소는 한 번만. 못 찾은 주소는 null
    assert res.json() == {"items": [{"url": "https://news.example/1", "imageUrl": "https://img.example/1.jpg"},
                                    {"url": "https://news.example/2", "imageUrl": None}]}
    assert fake_collectors["calls"] == [("thumbnails", ["https://news.example/1", "https://news.example/2"],
                                         str(tmp_path / "raw"))]  # 중복을 뺀 뒤 수집기에 넘긴다


@pytest.mark.parametrize("body", [{"urls": []}, {"urls": ["https://news.example/1"] * 51}, {"urls": [""]},
                                  {"urls": ["x" * 2049]}])
def test_invalid_live_thumbnails_requests_are_rejected(make_client, fake_collectors, tmp_path, body):
    client = make_client(lambda ctx, payload: {}, datasync_data_dir=str(tmp_path))
    assert client.post(f"{NEWS}/live-thumbnails", json=body, headers=HEADERS).status_code == 422


def test_live_thumbnails_needs_a_raw_folder_and_the_internal_key(make_client, fake_collectors):
    client = make_client(lambda ctx, payload: {})  # datasync_data_dir 없음(agent 서버와 같은 설정)
    assert client.post(f"{NEWS}/live-thumbnails", json={"urls": ["https://news.example/1"]},
                       headers=HEADERS).status_code == 501
    assert client.post(f"{NEWS}/live-thumbnails", json={"urls": ["https://news.example/1"]}).status_code == 401


def test_lookup_returns_selected_articles_and_respects_the_as_of_date(make_client, fake_collectors, tmp_path):
    client = make_client(lambda ctx, payload: {}, datasync_data_dir=str(tmp_path))
    fake_collectors["selected"] = {"0123456789abcdef": "2025-04-22", "fedcba9876543210": "2025-07-01"}

    res = client.post(f"{NEWS}/pins/lookup", json={"articleIds": ["0123456789abcdef", "fedcba9876543210", "1111111111111111"],
                                                   "asOfDate": "2025-06-30"}, headers=HEADERS)

    assert res.status_code == 200
    body = res.json()
    assert [a["article_id"] for a in body["articles"]] == ["0123456789abcdef"]  # 판과 같은 snake_case 칸
    assert body["articles"][0]["cite"] == "[news:0123456789abcdef]"
    assert body["missing"] == ["fedcba9876543210", "1111111111111111"]       # 기준 시점 뒤 · 고른 적 없음
    assert fake_collectors["calls"][-1][:3] == ("lookup", str(tmp_path / "raw"),
                                                ["0123456789abcdef", "fedcba9876543210", "1111111111111111"])


@pytest.mark.parametrize("body", [{"articleIds": []}, {"articleIds": ["a"] * 51}, {"articleIds": ["a"], "asOfDate": "2025-13-01"}])
def test_invalid_lookup_requests_are_rejected(make_client, fake_collectors, tmp_path, body):
    client = make_client(lambda ctx, payload: {}, datasync_data_dir=str(tmp_path))
    assert client.post(f"{NEWS}/pins/lookup", json=body, headers=HEADERS).status_code == 422


def test_lookup_needs_a_raw_folder_and_the_internal_key(make_client, fake_collectors):
    client = make_client(lambda ctx, payload: {})  # datasync_data_dir 없음(agent 서버와 같은 설정)
    assert client.post(f"{NEWS}/pins/lookup", json={"articleIds": ["0123456789abcdef"]}, headers=HEADERS).status_code == 501
    assert client.post(f"{NEWS}/pins/lookup", json={"articleIds": ["0123456789abcdef"]}).status_code == 401


def test_pin_needs_a_raw_folder_and_the_news_routes_need_the_internal_key(make_client, fake_collectors):
    client = make_client(lambda ctx, payload: {})  # datasync_data_dir 없음(agent 서버와 같은 설정)
    assert client.post(f"{NEWS}/pins", json={"corpCode": "00159023", "item": {}}, headers=HEADERS).status_code == 501
    assert client.post(f"{NEWS}/live-search", json={"query": "요금", "corpCode": "00159023"}).status_code == 401


def test_servers_without_collectors_answer_not_implemented(make_client, monkeypatch):
    monkeypatch.setitem(sys.modules, "collectors", None)  # import가 실패하는 서버(agent)
    client = make_client(lambda ctx, payload: {})
    res = client.post(f"{NEWS}/live-search", json={"query": "요금", "corpCode": "00159023"}, headers=HEADERS)
    assert res.status_code == 501


COMPANY = {"shortName": "삼성전자", "name": "삼성전자"}


def test_company_info_is_ignored_by_old_collectors(make_client, fake_collectors, tmp_path):
    # 수집기가 company를 받지 않으면(#913 이전) 지금처럼 수집 설정으로 회사를 확인한다
    client = make_client(lambda ctx, payload: {}, datasync_data_dir=str(tmp_path))
    assert client.post(f"{NEWS}/live-search", json={"query": "실적", "corpCode": "00126380", "company": COMPANY},
                       headers=HEADERS).status_code == 422
    res = client.post(f"{NEWS}/live-search", json={"query": "요금", "corpCode": "00159023", "company": COMPANY},
                      headers=HEADERS)
    assert res.status_code == 200 and fake_collectors["calls"][-1] == ("search", "요금", "00159023", 30, "date")


def test_company_info_lets_new_collectors_search_and_pin_companies_outside_the_settings(
        make_client, fake_collectors, tmp_path, monkeypatch):
    news_live = sys.modules["collectors.news_live"]
    got = []

    def search(query, corp_code=None, display=30, sort="date", company=None):
        got.append(("search", corp_code, company))
        return []

    def pin(item, corp_code, query="", *, raw_dir, company=None):
        got.append(("pin", corp_code, company))
        return {"articleId": "0123456789abcdef", "selectedFile": "news_selected/x.json", "page": "saved",
                "publishedDate": None}

    monkeypatch.setattr(news_live, "search", search)
    monkeypatch.setattr(news_live, "pin", pin)
    client = make_client(lambda ctx, payload: {}, datasync_data_dir=str(tmp_path))
    assert client.post(f"{NEWS}/live-search", json={"query": "실적", "corpCode": "00126380", "company": COMPANY},
                       headers=HEADERS).status_code == 200
    assert client.post(f"{NEWS}/pins", json={"corpCode": "00126380", "item": {"title": "기사"}, "company": COMPANY},
                       headers=HEADERS).status_code == 200
    # 회사 정보가 없으면 새 수집기라도 수집 설정으로 확인한다
    assert client.post(f"{NEWS}/live-search", json={"query": "실적", "corpCode": "00126380"},
                       headers=HEADERS).status_code == 422
    expected = {"short_name": "삼성전자", "name": "삼성전자"}
    assert got == [("search", "00126380", expected), ("pin", "00126380", expected)]


@pytest.mark.parametrize("company", [{"shortName": "", "name": "x"}, {"shortName": "x" * 21, "name": "x"},
                                     {"name": "x"}])
def test_bad_company_info_is_rejected(make_client, fake_collectors, company):
    client = make_client(lambda ctx, payload: {})
    assert client.post(f"{NEWS}/live-search", json={"query": "요금", "corpCode": "00159023", "company": company},
                       headers=HEADERS).status_code == 422
