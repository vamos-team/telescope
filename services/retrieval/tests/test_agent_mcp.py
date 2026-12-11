"""agent용 MCP 입구(/mcp). 실제 HTTP 서버를 띄워 MCP 클라이언트로 연결한다."""
import asyncio
import json
import socket
import threading
import time

import httpx
import pytest
import uvicorn
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from agent_mcp.schemas import FinancialGrid
from config import Settings
from main import create_app
from stores.duckdb.grid import query_grid
from tests.conftest import API_KEY, EMBED, FIXTURE, KEYS, QUERY
from tests.test_company_validation import targets_version  # noqa: F401  (fixture)

SCOPE = {"X-Internal-Api-Key": API_KEY, "X-Scope-Job-Id": "job-1", "X-Scope-As-Of-Date": "2026-12-31",
         "X-Scope-Data-Version-Id": "1", "X-Scope-Duckdb-Path": FIXTURE, "X-Scope-Allowed-Document-Ids": "41,42,51,52,55,60",
         "X-Scope-Allowed-Document-Keys": f"41={KEYS['41']},42={KEYS['42']}", "X-Scope-Embed": EMBED}


@pytest.fixture(scope="module")
def server(data_root, chroma_path, file_storage_dir):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = create_app(Settings(internal_api_key=API_KEY, duckdb_local_root=str(data_root),
                              chroma_local_path=str(chroma_path), file_storage_dir=str(file_storage_dir),
                              mcp_max_concurrency=2))
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not srv.started:
            if not thread.is_alive() or time.monotonic() > deadline:
                pytest.fail("테스트 서버가 시작되지 않았습니다(포트 바인딩 실패 또는 시간 초과).")
            time.sleep(0.02)
        yield f"http://127.0.0.1:{port}"
    finally:
        srv.should_exit = True
        thread.join(5)


def _run(coro):
    return asyncio.run(coro)


async def _call(url, tool, args, headers=None, **kw):
    async with Client(StreamableHttpTransport(f"{url}/mcp/", headers=headers or SCOPE)) as c:
        return await c.call_tool(tool, args, raise_on_error=False, **kw)


def test_search_news_without_keywords_lists_recent(server) -> None:
    out = _run(_call(server, "search_news", {"corp_code": "SKT"})).structured_content
    assert [a["article_id"] for a in out["articles"]][:2] == ["a2", "1111111111111111"]


def test_get_news_articles_follows_scope_as_of(server) -> None:
    headers = SCOPE | {"X-Scope-As-Of-Date": "2025-09-30"}
    out = _run(_call(server, "get_news_articles", {"article_ids": ["a1", "a2", "2222222222222222"]}, headers)).structured_content
    assert [a["article_id"] for a in out["articles"]] == ["a1", "1111111111111111"]
    assert out["missing"] == ["a2"] and out["data_version_id"] == 1
    assert out["articles"][0]["corp_codes"] == ["00159023"] and out["articles"][0]["cite"] == "[news:a1]"
    assert [a["requested_ids"] for a in out["articles"]] == [["a1"], ["2222222222222222"]]


def test_get_news_articles_rejects_empty_ids(server) -> None:
    assert _run(_call(server, "get_news_articles", {"article_ids": []})).is_error


def test_get_price_history_follows_scope_as_of(server) -> None:
    headers = SCOPE | {"X-Scope-As-Of-Date": "2025-09-30"}
    out = _run(_call(server, "get_price_history", {"corp_code": "SKT"}, headers)).structured_content
    assert out["current_price"] == {"value": 51000.0, "unit": "원", "date": "2025-09-30"}
    assert [p["close"] for p in out["stock"]] == [50000.0, 51000.0] and len(out["kospi"]) == 2
    assert out["corp_code"] == "00159023"
    assert out["induty_code"] == "61220"


def test_get_price_history_unknown_company_is_invalid_query(server) -> None:
    assert _error(_run(_call(server, "get_price_history", {"corp_code": "삼성"})))["code"] == "INVALID_QUERY"


def _error(result) -> dict:
    assert result.is_error
    return json.loads(result.content[0].text)


def test_tools_have_no_scope_arguments(server) -> None:
    async def go():
        async with Client(StreamableHttpTransport(f"{server}/mcp/", headers=SCOPE)) as c:
            return await c.list_tools()
    tools = {t.name: t for t in _run(go())}
    assert set(tools) == {"get_filing_table", "query_financials", "search_documents", "get_document_table",
                          "search_documents_batch",
                          "read_uploaded_document", "build_chart", "search_news", "get_news_articles", "search_news_live",
                          "get_price_history",
                          "search_document_tables", "search_filing_tables", "list_note_tables",
                          "list_document_units", "get_document_unit", "find_in_document"}
    for t in tools.values():
        props = set(t.input_schema["properties"])
        assert not props & {"scope", "opened", "allowed", "store", "as_of_date", "data_version", "duckdb_path",
                            "allowed_document_ids"}
        assert t.description and t.output_schema
        assert t.annotations.read_only_hint and t.annotations.idempotent_hint


def test_wrong_api_key_is_401(server) -> None:
    for headers in ({}, {"X-Internal-Api-Key": "wrong"}):
        res = httpx.post(f"{server}/mcp/", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert res.status_code == 401 and res.json()["code"] == "UNAUTHORIZED"


@pytest.mark.parametrize("drop,change", [
    ("X-Scope-As-Of-Date", None),
    ("X-Scope-Job-Id", None),
    ("X-Scope-Duckdb-Path", None),                                   # 판 id만 있고 경로가 없다
    (None, {"X-Scope-As-Of-Date": "2026/03/31"}),
    (None, {"X-Scope-Duckdb-Path": "../secret.duckdb"}),
])
def test_bad_scope_is_tool_error(server, drop, change) -> None:
    headers = {k: v for k, v in SCOPE.items() if k != drop} | (change or {})
    body = _error(_run(_call(server, "get_filing_table", {"table_id": "20260318000001:D320000"}, headers)))
    assert body["code"] in ("INVALID_SCOPE", "INVALID_DATA_VERSION")


def test_no_data_version_means_no_table_tools(server) -> None:
    headers = {k: v for k, v in SCOPE.items() if k not in ("X-Scope-Data-Version-Id", "X-Scope-Duckdb-Path")}
    body = _error(_run(_call(server, "query_financials", {"corp_code": "00159023"}, headers)))
    assert body["code"] == "INVALID_SCOPE"


def test_get_filing_table_matches_screen_shape(server) -> None:
    r = _run(_call(server, "get_filing_table", {"table_id": "20260318000001:D320000", "max_rows": 1}))
    t = r.structured_content
    assert (t["table_id"], t["rcept_date"], t["basis"]) == ("20260318000001:D320000", "2026-03-18", "consolidated")
    assert t["cols"][0] == {"c": 0, "name": "당기", "period_type": "duration",
                            "start_date": "2025-01-01", "end_date": "2025-12-31"}
    assert t["rows"] == [{"r": 0, "label": "영업수익", "concept": "ifrs-full_Revenue", "std_concept": "ifrs-full_Revenue",
                          "depth": 0, "path": "", "values": [17000, 16000]}]
    assert (t["total_rows"], t["truncated"]) == (3, True)
    assert t["cite_format"] == "[20260318000001:D320000#r{r}c{c}]"


def test_as_of_hides_later_table(server) -> None:
    headers = SCOPE | {"X-Scope-As-Of-Date": "2026-03-31"}
    body = _error(_run(_call(server, "get_filing_table", {"table_id": "20260515000001:D320000"}, headers)))
    assert body["code"] == "TABLE_NOT_FOUND"


def test_unknown_account_error_lists_valid_keys(server) -> None:
    body = _error(_run(_call(server, "query_financials", {"corp_code": "00159023", "accounts": ["sales"]})))
    assert body["code"] == "INVALID_QUERY" and "revenue" in body["accounts"]


def test_query_financials_last_quarter_follows_as_of(server) -> None:
    headers = SCOPE | {"X-Scope-As-Of-Date": "2026-03-31"}
    r = _run(_call(server, "query_financials", {"corp_code": "SKT", "accounts": ["revenue"], "compact": True}, headers))
    out = r.structured_content
    assert out["quarters"][-1] == "2025Q4" and out["data_version_id"] == 1
    assert out["rows"][-1] == {"quarter": "2025Q4", "account": "revenue", "value": 17000,
                               "cite": "[20260318000001:D320000#r0c0]"}


def test_build_chart_follows_scope_as_of(server) -> None:
    r = _run(_call(server, "build_chart", {"kind": "perf_combo", "company": "SKT", "unit": "eok"}))
    out = r.structured_content
    assert out["chart_type"] == "combo" and out["as_of_date"] == "2026-12-31" and out["labels"] == ["2025"]
    assert out["series"][0]["points"][0]["cites"] == ["[20260318000001:D320000#r0c0]"]
    early = _run(_call(server, "build_chart", {"kind": "perf_combo", "company": "SKT"}, SCOPE | {"X-Scope-As-Of-Date": "2026-03-01"}))
    assert early.structured_content["labels"] == []
    assert _error(_run(_call(server, "build_chart", {"kind": "kpis"})))["code"] == "INVALID_QUERY"


def test_two_jobs_at_once_keep_their_own_scope(server) -> None:
    early = SCOPE | {"X-Scope-Job-Id": "early", "X-Scope-As-Of-Date": "2026-03-31"}
    late = SCOPE | {"X-Scope-Job-Id": "late"}
    args = {"corp_code": "00159023", "accounts": ["revenue"], "compact": True}

    async def go():
        calls = [_call(server, "query_financials", args, h) for h in (early, late) * 4]
        return await asyncio.gather(*calls)
    results = _run(go())
    lasts = [r.structured_content["quarters"][-1] for r in results]
    assert lasts == ["2025Q4", "2026Q1"] * 4


def test_search_documents_stays_in_scope(server) -> None:
    hits = _run(_call(server, "search_documents", {"query_embedding": QUERY})).structured_content["hits"]
    assert hits and {h["document_version_id"] for h in hits} <= {"41", "42"}
    assert hits[0]["cite"] == "[doc:41]" and hits[0]["page"] == 3
    earlier = {**SCOPE, "X-Scope-As-Of-Date": "2026-01-31"}
    hits = _run(_call(server, "search_documents", {"query_embedding": QUERY}, earlier)).structured_content["hits"]
    assert {h["document_version_id"] for h in hits} == {"42"}


def test_search_documents_by_period(server) -> None:
    def hits(period):
        return _run(_call(server, "search_documents", {"query_embedding": QUERY, "period": period}))

    assert hits("2025Q4").structured_content["hits"]
    assert hits("2025Q1").structured_content["hits"] == []
    assert hits("2025년").is_error


def test_search_documents_needs_allowed_list(server) -> None:
    no_list = {k: v for k, v in SCOPE.items() if k != "X-Scope-Allowed-Document-Ids"}
    assert _error(_run(_call(server, "search_documents", {"query_embedding": QUERY}, no_list)))["code"] == "INVALID_SCOPE"
    empty = {**SCOPE, "X-Scope-Allowed-Document-Ids": "", "X-Scope-Allowed-Document-Keys": ""}
    assert _run(_call(server, "search_documents", {"query_embedding": QUERY}, empty)).structured_content["hits"] == []
    no_embed = {k: v for k, v in SCOPE.items() if k != "X-Scope-Embed"}
    assert _error(_run(_call(server, "search_documents", {"query_embedding": QUERY}, no_embed)))["code"] == "INVALID_SCOPE"


@pytest.mark.parametrize("keys", [
    "43=ir:lgu-2025q3@cccc11112222",       # 허용 문서 번호 밖
    "41=ir:skt-2025q4",                     # 지문 없음
    "41=a@1,41=a@2",                        # 같은 번호에 버전 둘
])
def test_bad_document_keys_is_invalid_scope(server, keys) -> None:
    headers = {**SCOPE, "X-Scope-Allowed-Document-Keys": keys}
    assert _error(_run(_call(server, "search_documents", {"query_embedding": QUERY}, headers)))["code"] == "INVALID_SCOPE"


def test_search_documents_reports_missing_and_mismatch(server) -> None:
    ids = {"X-Scope-Allowed-Document-Ids": "41,45,46"}
    missing = {**SCOPE, **ids, "X-Scope-Allowed-Document-Keys": f"41={KEYS['41']},46={KEYS['46']}"}
    out = _run(_call(server, "search_documents", {"query_embedding": QUERY}, missing)).structured_content
    assert out["missing_documents"] == [{"document_version_id": "46", "doc_version": KEYS["46"]}]
    mismatch = {**SCOPE, **ids, "X-Scope-Allowed-Document-Keys": f"41={KEYS['41']},45={KEYS['45']}"}
    err = _error(_run(_call(server, "search_documents", {"query_embedding": QUERY}, mismatch)))
    assert err["code"] == "EMBED_MISMATCH" and err["documents"][0]["document_version_id"] == "45"


def test_search_documents_batch_matches_single(server) -> None:
    other = [-x for x in QUERY]
    singles = [_run(_call(server, "search_documents", {"query_embedding": q})).structured_content for q in (QUERY, other)]
    got = _run(_call(server, "search_documents_batch", {"query_embeddings": [QUERY, other]})).structured_content
    assert got["results"] == [s["hits"] for s in singles] and got["results"][0]
    assert got["missing_documents"] == singles[0]["missing_documents"]
    earlier = {**SCOPE, "X-Scope-As-Of-Date": "2026-01-31"}
    got = _run(_call(server, "search_documents_batch", {"query_embeddings": [QUERY]}, earlier)).structured_content
    assert {h["document_version_id"] for h in got["results"][0]} == {"42"}
    empty = {**SCOPE, "X-Scope-Allowed-Document-Ids": "", "X-Scope-Allowed-Document-Keys": ""}
    got = _run(_call(server, "search_documents_batch", {"query_embeddings": [QUERY, other]}, empty)).structured_content
    assert got["results"] == [[], []]
    err = _error(_run(_call(server, "search_documents_batch", {"query_embeddings": [QUERY] * 33})))
    assert err["code"] == "INVALID_QUERY"


def test_get_document_table(server) -> None:
    hit = _run(_call(server, "search_documents", {"query_embedding": QUERY})).structured_content["hits"][0]
    t = _run(_call(server, "get_document_table", {"table_id": hit["table_ids"][0]})).structured_content
    assert (t["document_version_id"], t["cite"], t["origin"]) == ("41", "[doc:41]", "code")
    assert t["rows"][1] == ["AI 데이터센터", "3,500"]
    err = _error(_run(_call(server, "get_document_table", {"table_id": "ir:skt-2023q4#v12-0"})))
    assert err["code"] == "DOCUMENT_NOT_ALLOWED"


def test_search_document_tables(server) -> None:
    got = _run(_call(server, "search_document_tables", {"corp_code": "SKT", "keywords": ["무선"]})).structured_content
    assert got["data_version_id"] == 1
    t = got["tables"][0]
    assert (t["table_id"], t["document_version_id"], t["cite"]) == ("ir:skt-2025q4#t3", "41", "[doc:41]")
    assert t["rows"] == [["무선", "1,200"]]
    # 허용 목록에 없는 문서의 표는 나오지 않는다
    only_42 = {**SCOPE, "X-Scope-Allowed-Document-Keys": f"42={KEYS['42']}"}
    assert _run(_call(server, "search_document_tables", {"corp_code": "SKT", "keywords": ["무선"]},
                      only_42)).structured_content["tables"] == []
    err = _error(_run(_call(server, "search_document_tables", {"corp_code": "삼성", "keywords": ["무선"]})))
    assert err["code"] == "INVALID_QUERY"


def test_read_uploaded_document(server) -> None:
    doc = _run(_call(server, "read_uploaded_document", {"document_version_id": "51"})).structured_content
    assert doc["published_date"] == "2026-03-02" and doc["cite"] == "[doc:51]"
    assert [(f["label"], f["cite"]) for f in doc["figures"]] == [("설비투자", "[doc:51#f0]"), ("인건비", "[doc:51#f1]")]


@pytest.mark.parametrize("doc,code", [
    ("99", "DOCUMENT_NOT_ALLOWED"),   # 파일은 없어도 허용 목록부터 본다
    ("54", "DOCUMENT_NOT_ALLOWED"),   # 파일이 있어도 허용 목록에 없으면 읽지 않는다
    ("52", "DOCUMENT_NOT_ALLOWED"),   # 기준 시점 뒤 발행
    ("60", "UPLOAD_NOT_READY"),
    ("41", "DOCUMENT_NOT_ALLOWED"),   # 공용 문서는 문서 검색·원문 표로 읽는다
    ("55", "UPLOAD_INVALID"),
])
def test_read_uploaded_document_errors(server, doc, code) -> None:
    err = _error(_run(_call(server, "read_uploaded_document", {"document_version_id": doc})))
    assert err["code"] == code


def test_compact_keeps_value_and_cite_only(cur) -> None:
    out = FinancialGrid.from_grid(query_grid(cur, "00159023", ["revenue"]), 1, compact=True).model_dump()
    assert set(out["rows"][0]) == {"quarter", "account", "value", "cite"}


def test_invalid_arguments_are_json_errors(server) -> None:
    err = _error(_run(_call(server, "query_financials", {"corp_code": "00159023", "max_quarters": 0})))
    assert err["code"] == "INVALID_QUERY" and err["errors"][0]["field"] == "max_quarters"


def test_lease_enters_and_exits_off_the_event_loop() -> None:
    from contextlib import contextmanager
    from types import SimpleNamespace

    from agent_mcp.deps import leased_version, parse_scope

    seen = {}

    class Versions:
        @contextmanager
        def lease(self, version):
            seen["enter"] = threading.get_ident()
            yield "opened"
            seen["exit"] = threading.get_ident()

    async def go():
        loop_thread = threading.get_ident()
        request = SimpleNamespace(state=SimpleNamespace(versions=Versions()))
        async with leased_version(parse_scope(SCOPE), request) as opened:
            assert opened == "opened"
        return loop_thread

    loop_thread = _run(go())
    assert seen["enter"] != loop_thread and seen["exit"] != loop_thread


def test_screen_and_mcp_share_cached_chart(server, monkeypatch) -> None:
    from viz import presets

    calls = 0
    orig = presets.build_preset

    def spy(*args, **kwargs):
        nonlocal calls
        calls += 1
        return orig(*args, **kwargs)

    monkeypatch.setattr(presets, "build_preset", spy)
    # 화면 HTTP 입구에서 먼저 계산(as_of=2026-12-31, unit=bil — SCOPE·MCP와 같은 인자)
    res = httpx.post(
        f"{server}/internal/v1/viz/chart",
        headers={"X-Internal-Api-Key": API_KEY},
        json={"dataVersion": {"id": 1, "duckdbPath": FIXTURE}, "asOfDate": "2026-12-31",
              "kind": "margin_lines", "company": "SKT", "period": "y", "basis": "consolidated", "unit": "bil"},
    )
    assert res.status_code == 200, res.text
    assert calls == 1

    # 같은 인자로 MCP build_chart를 부르면 다시 계산하지 않고 저장한 결과를 돌려준다
    mcp_res = _run(_call(server, "build_chart", {
        "kind": "margin_lines", "company": "SKT", "period": "y", "basis": "consolidated", "unit": "bil",
    }))
    assert not mcp_res.is_error and calls == 1
    assert mcp_res.structured_content["labels"] == res.json()["labels"]
    assert mcp_res.structured_content["series"][0]["points"][0]["value"] == res.json()["series"][0]["points"][0]["value"]

    # 인자(unit)가 다르면 따로 계산한다
    res2 = httpx.post(
        f"{server}/internal/v1/viz/chart",
        headers={"X-Internal-Api-Key": API_KEY},
        json={"dataVersion": {"id": 1, "duckdbPath": FIXTURE}, "asOfDate": "2026-12-31",
              "kind": "margin_lines", "company": "SKT", "period": "y", "basis": "consolidated", "unit": "eok"},
    )
    assert res2.status_code == 200 and calls == 2


def test_search_news_follows_scope_as_of(server) -> None:
    headers = SCOPE | {"X-Scope-As-Of-Date": "2025-09-30"}
    out = _run(_call(server, "search_news", {"corp_code": "SKT", "keywords": ["해킹"]}, headers)).structured_content
    assert [a["article_id"] for a in out["articles"]] == ["a1"] and out["data_version_id"] == 1
    assert out["articles"][0]["cite"] == "[news:a1]"


def test_search_news_needs_data_version(server) -> None:
    headers = {k: v for k, v in SCOPE.items() if k not in ("X-Scope-Data-Version-Id", "X-Scope-Duckdb-Path")}
    body = _error(_run(_call(server, "search_news", {"corp_code": "SKT", "keywords": ["해킹"]}, headers)))
    assert body["code"] == "INVALID_SCOPE"


def test_search_news_unknown_company_is_invalid_query(server) -> None:
    body = _error(_run(_call(server, "search_news", {"corp_code": "삼성", "keywords": ["해킹"]})))
    assert body["code"] == "INVALID_QUERY"


def test_search_news_accepts_date_from_string_and_corp_code(server) -> None:
    r = _run(_call(server, "search_news", {"corp_code": "00159023", "keywords": ["해킹"], "date_from": "2025-06-01"}))
    assert [a["article_id"] for a in r.structured_content["articles"]] == ["a2"]


def test_company_tools_accept_a_company_only_in_the_version_table(server, targets_version) -> None:
    """뉴스·주가·공시 표 검색은 판의 대상 회사 표로 회사를 찾는다(#917). 표 없는 예전 판은 지금처럼 모르는 회사다."""
    headers = SCOPE | {"X-Scope-Data-Version-Id": str(targets_version["id"]),
                       "X-Scope-Duckdb-Path": targets_version["duckdbPath"]}
    for tool, args in (("search_news", {"corp_code": "삼성전자"}), ("get_price_history", {"corp_code": "00126380"})):
        out = _run(_call(server, tool, args, headers))
        assert not out.is_error, out
        assert _error(_run(_call(server, tool, args)))["code"] == "INVALID_QUERY"
