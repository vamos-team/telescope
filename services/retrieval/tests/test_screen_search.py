import array
import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

from config import Settings
from errors import EmbedUnavailable
from main import create_app
from stores.duckdb.metrics import METRICS
from stores.embedder import QueryEmbedder
from tests.conftest import API_KEY, EMBED, KEYS, OLD_41, OTHER_EMBED, QUERY, VERSION

AS_OF = "2026-12-31"


def _docs(*ids: str) -> list[dict[str, str]]:
    return [{"documentVersionId": i, "docVersion": KEYS[i]} for i in ids]


@pytest.fixture
def calls(monkeypatch) -> list[tuple[str, str]]:
    seen: list[tuple[str, str]] = []

    def encode(self, embed: str, text: str) -> list[float]:
        seen.append((embed, text))
        return QUERY

    monkeypatch.setattr(QueryEmbedder, "encode", encode)
    return seen


@pytest.fixture
def search(calls, data_root, chroma_path):
    app = create_app(Settings(internal_api_key=API_KEY, duckdb_local_root=str(data_root),
                              chroma_local_path=str(chroma_path)))
    with TestClient(app) as c:
        c.headers["X-Internal-Api-Key"] = API_KEY
        yield lambda **body: c.post("/internal/v1/documents/search", json={
            "dataVersion": VERSION, "asOfDate": AS_OF, "embed": EMBED, "q": "AI 데이터센터 매출", **body})


def test_metric_keys_follow_metrics_in_order(api) -> None:
    res = api.get("/internal/v1/financials/metrics/keys")
    assert res.status_code == 200
    keys = res.json()["keys"]
    assert [k["id"] for k in keys] == [m.id for m in METRICS]
    assert keys[0] == {"id": "rev", "name": "매출(영업수익)", "kind": "flow", "quarterly": True, "separateFor": ["SKT"]}
    assert {"id": "dps", "name": "주당 배당금", "kind": "none", "quarterly": False, "separateFor": []} in keys


def test_metric_keys_need_internal_key(api) -> None:
    assert api.get("/internal/v1/financials/metrics/keys", headers={"X-Internal-Api-Key": "wrong"}).status_code == 401


def test_search_returns_hits_in_allowed_versions_only(search, calls) -> None:
    res = search(documents=_docs("41", "42", "46"), limit=5)
    assert res.status_code == 200
    got = res.json()
    assert calls == [(EMBED, "AI 데이터센터 매출")]
    assert got["asOfDate"] == AS_OF
    assert got["dataset"] == {"dataVersionId": VERSION["id"]}
    assert {h["documentVersionId"] for h in got["hits"]} == {"41", "42"}
    assert all(h["docVersion"] == KEYS[h["documentVersionId"]] for h in got["hits"])
    assert "AI 데이터센터 매출 옛 문장" not in [h["text"] for h in got["hits"]]
    top = got["hits"][0]
    assert top == {
        "documentVersionId": "41", "docVersion": KEYS["41"], "documentKey": KEYS["41"].split("@")[0],
        "company": "00159023", "docType": "IR", "period": "2025Q4", "publishedDate": "2026-02-10",
        "unitId": "u3", "page": 3, "section": None, "tableIds": ["ir:skt-2025q4#t3"],
        "text": "AI 데이터센터 매출이 전년 대비 크게 늘었다", "score": 1.0, "cite": "[doc:41]",
    }
    assert got["missingDocuments"] == [{"documentVersionId": "46", "docVersion": KEYS["46"]}]


def test_old_content_version_is_searched_only_when_allowed(search) -> None:
    got = search(documents=[{"documentVersionId": "41", "docVersion": OLD_41}]).json()
    assert [h["text"] for h in got["hits"]] == ["AI 데이터센터 매출 옛 문장"]


def test_search_respects_as_of_date_and_company(search) -> None:
    got = search(documents=_docs("41", "44"), asOfDate="2026-12-31").json()
    assert {h["documentVersionId"] for h in got["hits"]} == {"41"}
    got = search(documents=_docs("41", "42", "43"), corpCode="KT").json()
    assert {h["documentVersionId"] for h in got["hits"]} == {"42"}


def test_no_documents_skip_embedding(search, calls) -> None:
    got = search(documents=[]).json()
    assert (got["hits"], got["missingDocuments"], calls) == ([], [], [])


def test_other_embed_model_is_rejected(search) -> None:
    res = search(documents=_docs("41", "45"))
    assert (res.status_code, res.json()["code"]) == (422, "EMBED_MISMATCH")
    assert res.json()["documents"][0]["document_version_id"] == "45"
    assert search(documents=_docs("41"), embed=OTHER_EMBED).json()["code"] == "EMBED_MISMATCH"


def test_nbsp_query_is_passed_through_like_research(search, calls) -> None:
    assert search(documents=_docs("41"), q="\u00a0").status_code == 200
    assert calls == [(EMBED, "\u00a0")]


def test_two_versions_for_one_document_are_rejected(search, calls) -> None:
    res = search(documents=_docs("41") + [{"documentVersionId": "41", "docVersion": OLD_41}])
    assert (res.status_code, res.json()["code"]) == (422, "INVALID_QUERY")
    assert calls == []


@pytest.mark.parametrize("body", [
    {"q": ""},
    {"q": "가" * 201},
    {"limit": 51},
    {"embed": "no-revision"},
    {"asOfDate": None},
    {"documents": [{"documentVersionId": "41", "docVersion": "a|b@c"}]},
    {"unknown": 1},
])
def test_bad_requests_are_rejected(search, calls, body) -> None:
    payload = {"documents": _docs("41"), **body}
    assert search(**payload).status_code == 422
    assert calls == []


def test_search_needs_internal_key(api) -> None:
    res = api.post("/internal/v1/documents/search", headers={"X-Internal-Api-Key": "wrong"}, json={})
    assert res.status_code == 401


def test_model_server_failure_is_unavailable(data_root, chroma_path) -> None:
    app = create_app(Settings(internal_api_key=API_KEY, duckdb_local_root=str(data_root),
                              chroma_local_path=str(chroma_path), model_server_url="http://127.0.0.1:9",
                              model_server_timeout_seconds=1))
    with TestClient(app) as c:
        res = c.post("/internal/v1/documents/search", headers={"X-Internal-Api-Key": API_KEY}, json={
            "dataVersion": VERSION, "asOfDate": AS_OF, "embed": EMBED, "q": "매출", "documents": _docs("41")})
    assert (res.status_code, res.json()["code"]) == (503, "EMBED_UNAVAILABLE")


def test_search_without_store_is_unavailable(calls, data_root) -> None:
    app = create_app(Settings(internal_api_key=API_KEY, duckdb_local_root=str(data_root)))
    with TestClient(app) as c:
        res = c.post("/internal/v1/documents/search", headers={"X-Internal-Api-Key": API_KEY}, json={
            "dataVersion": VERSION, "asOfDate": AS_OF, "embed": EMBED, "q": "매출", "documents": _docs("41")})
    assert (res.status_code, res.json()["code"]) == (503, "DOCUMENTS_UNAVAILABLE")


class _ModelServer(BaseHTTPRequestHandler):
    reply: tuple[int, bytes] = (200, b"")
    seen: list[dict] = []
    truncate = False

    def do_POST(self) -> None:
        self.seen.append({"path": self.path, **json.loads(self.rfile.read(int(self.headers["Content-Length"])))})
        status, body = self.reply
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body) + (1000 if self.truncate else 0)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_) -> None:
        pass


@pytest.fixture
def model_server():
    _ModelServer.seen = []
    _ModelServer.truncate = False
    server = HTTPServer(("127.0.0.1", 0), _ModelServer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", _ModelServer
    server.shutdown()
    server.server_close()


def _vectors(rows: list[list[float]]) -> bytes:
    flat = array.array("f", [x for r in rows for x in r])
    dim = len(rows[0]) if rows else 0
    return json.dumps({"shape": [len(rows), dim], "vectors": base64.b64encode(flat.tobytes()).decode()}).encode()


def test_embedder_sends_model_and_revision(model_server) -> None:
    url, handler = model_server
    handler.reply = (200, _vectors([[0.5, -0.25, 1.0]]))
    assert QueryEmbedder(url + "/", 5).encode("org/model/sub@abc123", "질문") == [0.5, -0.25, 1.0]
    assert handler.seen == [{"path": "/embed", "model": "org/model/sub", "revision": "abc123", "texts": ["질문"]}]


@pytest.mark.parametrize("reply", [
    (500, b"{}"),
    (422, b"{}"),
    (200, b"not json"),
    (200, b'{"shape": [1, 3]}'),
    (200, _vectors([[1.0, 0.0], [0.0, 1.0]])),
    (200, json.dumps({"shape": [1, 3], "vectors": base64.b64encode(array.array("f", [1.0]).tobytes()).decode()}).encode()),
])
def test_embedder_failures_are_unavailable(model_server, reply) -> None:
    url, handler = model_server
    handler.reply = reply
    with pytest.raises(EmbedUnavailable):
        QueryEmbedder(url, 5).encode(EMBED, "질문")


def test_embedder_truncated_reply_is_unavailable(model_server) -> None:
    url, handler = model_server
    handler.reply = (200, _vectors([[1.0, 0.0]]))
    handler.truncate = True
    with pytest.raises(EmbedUnavailable):
        QueryEmbedder(url, 5).encode(EMBED, "질문")


def test_embedder_unreachable_is_unavailable() -> None:
    with pytest.raises(EmbedUnavailable):
        QueryEmbedder("http://127.0.0.1:9", 1).encode(EMBED, "질문")
