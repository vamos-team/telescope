"""네이버 뉴스 실시간 검색 도구(search_news_live, #756). 가짜 ingestion-worker를 띄워 MCP로 부른다."""
import json
import socket
import threading
import time
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import uvicorn
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from config import Settings
from errors import InvalidQuery, NewsLiveUnavailable
from main import create_app
from stores.ingest import IngestClient
from tests.conftest import API_KEY

# 판 없이도 부를 수 있다(판 헤더를 뺀다)
SCOPE = {"X-Internal-Api-Key": API_KEY, "X-Scope-Job-Id": "job-live", "X-Scope-As-Of-Date": "2025-06-30"}
ITEM = {"title": "SKT 해킹 사고", "originallink": "https://www.yna.co.kr/view/1", "link": "https://n.news.naver.com/1",
        "pubDate": "Tue, 22 Apr 2025 09:00:00 +0900", "description": "유심 정보 유출"}


def _card(key: str, day: str | None, **kw) -> dict:
    return {"id": f"news:{key}", "kind": "news", "company": "SKT", "title": f"기사 {key}", "publisher": "연합뉴스",
            "date": day or "", "publishedAt": None, "summary": f"요약 {key}", "figures": [],
            "url": f"https://www.yna.co.kr/view/{key}", "tags": [], "item": ITEM} | kw


class FakeIngest:
    """job-shell /internal/v1/news/live-search 흉내. 받은 요청을 남기고 정해 둔 응답을 준다."""

    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.status = 200
        self.body: dict = {"items": []}
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                fake.requests.append({"path": self.path, "key": self.headers.get("X-Internal-Api-Key"),
                                      "body": json.loads(raw)})
                out = json.dumps(fake.body).encode()
                self.send_response(fake.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *args) -> None:
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def reply(self, status: int, body: dict) -> None:
        self.status, self.body = status, body
        self.requests.clear()


@pytest.fixture(scope="module")
def ingest():
    fake = FakeIngest()
    yield fake
    fake.http.shutdown()


@pytest.fixture(scope="module")
def server(data_root, ingest):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = create_app(Settings(internal_api_key=API_KEY, duckdb_local_root=str(data_root),
                              ingest_service_base_url=ingest.url + "/"))
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not srv.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            pytest.fail("테스트 서버가 시작되지 않았습니다.")
        time.sleep(0.02)
    yield f"http://127.0.0.1:{port}"
    srv.should_exit = True
    thread.join(5)


def _call(url: str, args: dict, headers: dict | None = None):
    import asyncio

    async def go():
        async with Client(StreamableHttpTransport(f"{url}/mcp/", headers=headers or SCOPE)) as c:
            return await c.call_tool("search_news_live", args, raise_on_error=False)
    return asyncio.run(go())


def _error(result) -> dict:
    assert result.is_error
    return json.loads(result.content[0].text)


def test_scope_as_of_goes_to_ingest_not_arguments(server, ingest) -> None:
    ingest.reply(200, {"items": []})
    out = _call(server, {"corp_code": "SKT", "query": "SKT 해킹"}).structured_content
    assert out == {"articles": []}
    [req] = ingest.requests
    assert req["path"] == "/internal/v1/news/live-search" and req["key"] == API_KEY
    assert req["body"] == {"query": "SKT 해킹", "corpCode": "00159023", "display": 50, "sort": "sim",
                           "asOfDate": "2025-06-30"}


def test_result_shape_and_filters(server, ingest) -> None:
    ingest.reply(200, {"items": [
        _card("aaaa", "2025-04-22"),
        _card("late", "2025-07-01"),            # 기준 시점 뒤: 서버가 놓쳐도 뺀다
        _card("nodate", None),                  # 발행일 모름
        _card("aaaa", "2025-04-22"),            # 같은 기사 두 번
        _card("noitem", "2025-04-20", item={}),  # 고르기에 넘길 원본이 없다
        _card("bbbb", "2025-04-23", url="", summary=""),
        _card("cccc", "2025-04-24"),
    ]})
    out = _call(server, {"corp_code": "00159023", "query": "유심 유출", "sort": "date", "limit": 2}).structured_content
    assert ingest.requests[0]["body"]["sort"] == "date"
    assert [a["article_id"] for a in out["articles"]] == ["aaaa", "bbbb"]
    first, second = out["articles"]
    assert first == {"article_id": "aaaa", "title": "기사 aaaa", "publisher": "연합뉴스", "published_date": "2025-04-22",
                     "url": "https://www.yna.co.kr/view/aaaa", "description": "요약 aaaa", "cite": "[news:aaaa]",
                     "item": ITEM}
    assert second["url"] is None and second["description"] is None


@pytest.mark.parametrize("status,detail,code", [
    (503, "네이버 뉴스 키가 없어 실시간 검색을 할 수 없습니다.", "NEWS_LIVE_UNAVAILABLE"),
    (502, "네이버 뉴스 검색에 실패했습니다.", "NEWS_LIVE_UNAVAILABLE"),
    (501, "이 서버는 뉴스 실시간 검색을 맡지 않습니다.", "NEWS_LIVE_UNAVAILABLE"),
    (401, "Unauthorized", "NEWS_LIVE_UNAVAILABLE"),
    (422, "뉴스 수집 대상 회사가 아닙니다.", "INVALID_QUERY"),
])
def test_ingest_errors_become_tool_errors(server, ingest, status, detail, code) -> None:
    ingest.reply(status, {"detail": detail})
    body = _error(_call(server, {"corp_code": "KT", "query": "KT 해킹"}))
    assert body["code"] == code
    if code == "NEWS_LIVE_UNAVAILABLE":
        assert body["status"] == status
    else:
        assert body["message"] == detail


def test_bad_response_shape_is_unavailable(server, ingest) -> None:
    ingest.reply(200, {"cards": []})
    assert _error(_call(server, {"corp_code": "SKT", "query": "SKT"}))["code"] == "NEWS_LIVE_UNAVAILABLE"


def test_unknown_company_does_not_call_ingest(server, ingest) -> None:
    ingest.reply(200, {"items": []})
    assert _error(_call(server, {"corp_code": "삼성", "query": "삼성 해킹"}))["code"] == "INVALID_QUERY"
    assert ingest.requests == []


def test_scope_is_required(server, ingest) -> None:
    headers = {k: v for k, v in SCOPE.items() if k != "X-Scope-As-Of-Date"}
    assert _error(_call(server, {"corp_code": "SKT", "query": "SKT"}, headers))["code"] == "INVALID_SCOPE"


@pytest.mark.parametrize("args", [{"corp_code": "SKT", "query": ""}, {"corp_code": "SKT", "query": "x", "limit": 21},
                                  {"corp_code": "SKT", "query": "x", "sort": "old"}])
def test_bad_arguments(server, args) -> None:
    assert _error(_call(server, args))["code"] == "INVALID_QUERY"


def test_only_live_tool_is_open_world(server) -> None:
    import asyncio

    async def go():
        async with Client(StreamableHttpTransport(f"{server}/mcp/", headers=SCOPE)) as c:
            return await c.list_tools()
    tools = {t.name: t for t in asyncio.run(go())}
    assert tools["search_news_live"].annotations.open_world_hint
    assert tools["search_news_live"].annotations.read_only_hint
    assert not any(t.annotations.open_world_hint for n, t in tools.items() if n != "search_news_live")


def test_client_without_url_or_connection_is_unavailable() -> None:
    with pytest.raises(NewsLiveUnavailable):
        IngestClient(None, API_KEY, 1).live_search("00159023", "SKT", "sim", date(2025, 6, 30), 10)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        closed = s.getsockname()[1]
    with pytest.raises(NewsLiveUnavailable):
        IngestClient(f"http://127.0.0.1:{closed}", API_KEY, 1).live_search("00159023", "SKT", "sim", date(2025, 6, 30), 10)


def test_client_422_without_text_detail_is_invalid_query() -> None:
    fake = FakeIngest()
    try:
        fake.reply(422, {"detail": [{"loc": ["body", "query"], "msg": "too long"}]})
        with pytest.raises(InvalidQuery, match="인자가 맞지 않습니다"):
            IngestClient(fake.url, API_KEY, 1).live_search("00159023", "x" * 101, "sim", date(2025, 6, 30), 10)
    finally:
        fake.http.shutdown()


def test_blank_query_is_rejected_here_and_padded_query_is_stripped(server, ingest) -> None:
    ingest.reply(200, {"items": []})
    body = _error(_call(server, {"corp_code": "SKT", "query": "   "}))
    assert body["code"] == "INVALID_QUERY" and [e["field"] for e in body["errors"]] == ["query"]
    assert ingest.requests == []
    _call(server, {"corp_code": "SKT", "query": "  SKT 해킹 "})
    assert ingest.requests[0]["body"]["query"] == "SKT 해킹"


def test_wrong_key_says_it_is_a_setting_problem(server, ingest) -> None:
    ingest.reply(401, {"code": "UNAUTHORIZED"})
    body = _error(_call(server, {"corp_code": "SKT", "query": "SKT"}))
    assert body["status"] == 401 and "연결 설정" in body["message"] and "다시 시도" not in body["message"]
