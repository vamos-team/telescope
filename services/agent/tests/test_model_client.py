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
    levers_outputs: list = []
    not_found_paths: tuple = ()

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
        if self.path in type(self).not_found_paths:
            self.send_response(404)
            self.end_headers()
            return
        if self.path == "/embed":
            flat = array.array("f", [0.5, 1 / 3, 2.0, 0.1])
            out = {"shape": [2, 2], "vectors": base64.b64encode(flat.tobytes()).decode()}
        elif self.path == "/predict/levers":
            out = {"outputs": type(self).levers_outputs, "model": {"name": "org/m", "revision": "a" * 40,
                                                                   "embed_model": "org/e", "embed_revision": "b" * 40}}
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
    _Server.seen, _Server.status, _Server.fail_first, _Server.not_found_paths = [], 200, 0, ()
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


class _Gpu(BaseHTTPRequestHandler):
    healthy = True
    down = False
    seen: list[str] = []

    def do_GET(self):
        self.send_response(200 if type(self).healthy else 503)
        self.end_headers()

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        type(self).seen.append(self.path)
        if type(self).down:
            self.send_response(503)
            self.end_headers()
            return
        flat = array.array("f", [0.5, 1.0])
        data = json.dumps({"device": "cuda", "shape": [1, 2], "vectors": base64.b64encode(flat.tobytes()).decode()}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def gpu_pair(monkeypatch):
    _Server.seen, _Server.status, _Server.fail_first, _Server.not_found_paths = [], 200, 0, ()
    _Gpu.healthy, _Gpu.down, _Gpu.seen = True, False, []
    cpu = HTTPServer(("127.0.0.1", 0), _Server)
    gpu = HTTPServer(("127.0.0.1", 0), _Gpu)
    for s in (cpu, gpu):
        threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setattr(M.time, "sleep", lambda s: None)
    now = [0.0]
    client = ModelServerClient(f"http://127.0.0.1:{cpu.server_port}", f"http://127.0.0.1:{gpu.server_port}",
                               gpu_check_seconds=30, clock=lambda: now[0])
    yield client, now
    cpu.shutdown()
    gpu.shutdown()


def test_uses_gpu_when_it_is_ready(gpu_pair):
    client, _ = gpu_pair

    client.embed("m", None, ["a"])

    assert _Gpu.seen == ["/embed"] and _Server.seen == [] and client.last_device == "cuda"


def test_uses_cpu_when_gpu_is_not_ready(gpu_pair):
    client, _ = gpu_pair
    _Gpu.healthy = False

    client.embed("m", None, ["a", "b"])

    assert _Gpu.seen == [] and len(_Server.seen) == 1


def test_falls_back_to_cpu_when_gpu_fails_and_rechecks_later(gpu_pair):
    client, now = gpu_pair
    _Gpu.down = True

    client.embed("m", None, ["a", "b"])
    client.embed("m", None, ["a", "b"])

    assert _Gpu.seen == ["/embed"] and len(_Server.seen) == 2
    _Gpu.down = False
    now[0] = 31
    client.embed("m", None, ["a"])
    assert _Gpu.seen == ["/embed", "/embed"]


def test_gpu_health_is_checked_once_per_interval(gpu_pair):
    client, now = gpu_pair
    _Gpu.healthy = False
    client.embed("m", None, ["a", "b"])
    _Gpu.healthy = True
    client.embed("m", None, ["a", "b"])

    assert _Gpu.seen == []
    now[0] = 31
    client.embed("m", None, ["a"])
    assert _Gpu.seen == ["/embed"]


def test_from_env_reads_gpu_url(monkeypatch):
    monkeypatch.setenv("MODEL_SERVER_URL", "http://cpu:8000")
    monkeypatch.setenv("MODEL_SERVER_GPU_URL", "http://gpu:8000/")
    c = ModelServerClient.from_env()
    assert c._gpu == "http://gpu:8000"
    monkeypatch.delenv("MODEL_SERVER_GPU_URL")
    assert ModelServerClient.from_env()._gpu is None


def test_embed_respects_timeout_budget_without_sleeping_past_deadline(monkeypatch):
    now = [0.0]
    seen_timeouts: list[float] = []
    slept: list[float] = []

    def fake_urlopen(req, timeout):
        seen_timeouts.append(timeout)
        now[0] += 0.6
        raise TimeoutError("slow")

    monkeypatch.setattr(M.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(M.time, "sleep", lambda s: slept.append(s))
    client = ModelServerClient("http://cpu:8000", clock=lambda: now[0])

    with pytest.raises(TimeoutError):
        client.embed("m", None, ["a"], timeout=1.5)

    # 남은 0.9초가 재시도 대기(1초)보다 짧아 sleep 없이 바로 중단한다
    assert seen_timeouts == [1.5]
    assert slept == []


def _model_output() -> dict:
    return {
        "tuple_prediction": {
            "opinion": {"label": "BUY", "probs": {"BUY": 0.8, "HOLD": 0.15, "SELL": 0.05}, "non_buy_prob": 0.2},
            "target_price": {"predicted_price": 70000.0, "predicted_return_pct": 12.0, "base_current_price": 52300.0,
                             "direction": {"label": "KEEP", "probs": {"UP": 0.2, "KEEP": 0.7, "DOWN": 0.1}}},
            "analysis_type": {"label": "EARN_REVIEW", "probs": {"EARN_REVIEW": 1.0}},
            "agenda_weights": [{"keyword": "요금", "weight": 0.1}],
            "evidence_types": {"segment": 0.69, "valuation": 0.4, "timing": 0.1, "one_off": 0.05},
        },
        "grounding_pointers": {"cell_pointer": {"top_cells": [], "fin_heatmap_2d": None, "prelim_weights": {}},
                               "context_pointer": [{"chunk_id": "c1", "weight": 1.0}]},
        "model": {"name": "x", "revision": "y", "embed_model": None, "embed_revision": None},
    }


def test_predict_levers_sends_levers_in_order_and_fills_model_info(server, sample_input):
    from prediction.schema import Lever

    _Server.levers_outputs = [_model_output(), _model_output()]
    levers = [Lever(mode="EARN_REVIEW"), Lever(mode="AUTO", broker_code="B1")]

    outs = server.predict_levers(sample_input, levers)

    path, body = _Server.seen[0]
    assert path == "/predict/levers" and [lv["mode"] for lv in body["levers"]] == ["EARN_REVIEW", "AUTO"]
    assert body["levers"][1]["broker_code"] == "B1" and body["input"]["stock_code"] == sample_input["stock_code"]
    assert len(outs) == 2 and outs[0].model.name == "org/m" and outs[0].model.revision == "a" * 40


def test_predict_levers_rejects_wrong_output_count(server, sample_input):
    from prediction.schema import Lever

    _Server.levers_outputs = [_model_output()]

    with pytest.raises(ModelServerError):
        server.predict_levers(sample_input, [Lever(), Lever()])


def test_predict_levers_client_error_is_not_retried(server, sample_input):
    from prediction.schema import Lever

    _Server.status = 422

    with pytest.raises(ModelServerError) as e:
        server.predict_levers(sample_input, [Lever()])

    assert e.value.client_error and len(_Server.seen) == 1


def test_predict_levers_falls_back_to_one_by_one_when_server_has_no_batch_path(server, sample_input):
    from prediction.schema import Lever

    _Server.not_found_paths = ("/predict/levers",)
    _Server.predict_output = _model_output()
    levers = [Lever(mode="AUTO"), Lever(mode="EARN_REVIEW"), Lever(mode="INITIATION")]

    outs = server.predict_levers(sample_input, levers)

    assert [p for p, _ in _Server.seen] == ["/predict/levers", "/predict", "/predict", "/predict"]
    assert [b["input"]["lever"]["mode"] for p, b in _Server.seen if p == "/predict"] == ["AUTO", "EARN_REVIEW", "INITIATION"]
    assert len(outs) == 3 and outs[0].model.name == "org/m"


def test_predict_levers_does_not_fall_back_on_other_client_errors(server, sample_input):
    from prediction.schema import Lever

    _Server.status = 422

    with pytest.raises(ModelServerError):
        server.predict_levers(sample_input, [Lever()])

    assert [p for p, _ in _Server.seen] == ["/predict/levers"]
