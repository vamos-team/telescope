import array
import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from prediction import model_client as M
from prediction.embed import QueryEmbedder, parse_embed
from prediction.model_client import ModelServerClient, ModelServerError


class _Server(BaseHTTPRequestHandler):
    seen: list[tuple[str, dict]] = []
    status = 200
    fail_first = 0
    predict_output: dict = {}

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).seen.append((self.path, body))
        if type(self).fail_first > 0:
            type(self).fail_first -= 1
            self.send_response(503)
            self.end_headers()
            return
        if type(self).status != 200:
            self.send_response(type(self).status)
            self.end_headers()
            return
        if self.path == "/embed":
            flat = array.array("f", [0.5, 1 / 3, 2.0, 0.1])
            out = {"shape": [2, 2], "vectors": base64.b64encode(flat.tobytes()).decode()}
        else:
            out = {"output": type(self).predict_output, "model": {"name": "org/m", "revision": "a" * 40,
                                                                  "embed_model": "org/e", "embed_revision": "b" * 40}}
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def server(monkeypatch):
    _Server.seen, _Server.status, _Server.fail_first = [], 200, 0
    httpd = HTTPServer(("127.0.0.1", 0), _Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setattr(M.time, "sleep", lambda s: None)
    yield ModelServerClient(f"http://127.0.0.1:{httpd.server_port}/")
    httpd.shutdown()


def test_parse_embed():
    assert parse_embed("org/model@abc") == ("org/model", "abc")
    assert parse_embed("org/model") == ("org/model", None)
    assert parse_embed("org/model@") == ("org/model", None)


def test_embed_restores_float32_exactly(server):
    got = server.embed("org/model", "abc", ["a", "b"])

    assert got == [array.array("f", [0.5, 1 / 3]).tolist(), array.array("f", [2.0, 0.1]).tolist()]
    assert _Server.seen == [("/embed", {"model": "org/model", "revision": "abc", "texts": ["a", "b"]})]


def test_query_embedder_splits_model_and_revision(server):
    QueryEmbedder(server).encode("org/model@abc", ["a", "b"])

    assert _Server.seen[0][1]["model"] == "org/model" and _Server.seen[0][1]["revision"] == "abc"


def test_retries_server_errors_then_succeeds(server):
    _Server.fail_first = 2

    server.embed("m", None, ["a", "b"])

    assert len(_Server.seen) == 3


def test_client_error_is_not_retried(server):
    _Server.status = 422

    with pytest.raises(ModelServerError, match="422"):
        server.embed("m", None, ["a"])

    assert len(_Server.seen) == 1


def test_gives_up_after_retries(server):
    _Server.fail_first = 99

    with pytest.raises(ModelServerError):
        server.embed("m", None, ["a"])

    assert len(_Server.seen) == M.RETRIES
