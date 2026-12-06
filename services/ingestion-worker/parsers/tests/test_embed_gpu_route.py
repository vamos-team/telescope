"""GPU 서빙이 준비되면 그쪽으로 보내고, 준비되지 않았거나 중간에 끊기면 CPU 서빙으로 넘어가며 사용한 장치를 남긴다."""
import base64
import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

import numpy as np

import parsers  # noqa: F401

A = sys.modules["parsers.align"]


def _server(device: str, state: dict):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200 if state.get("healthy", True) else 503)
            self.end_headers()

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state["posts"] = state.get("posts", 0) + 1
            if state.get("down"):
                self.send_response(503)
                self.end_headers()
                return
            vec = np.array([[len(t), 0.5] for t in body["texts"]], dtype=np.float32)
            out = json.dumps({"device": device, "shape": list(vec.shape),
                              "vectors": base64.b64encode(vec.tobytes()).decode()}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *args):
            pass

    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_port}"


class GpuRouteTest(unittest.TestCase):
    def setUp(self):
        self.cpu_state, self.gpu_state = {}, {}
        self.cpu, cpu_url = _server("cpu", self.cpu_state)
        self.gpu, gpu_url = _server("cuda", self.gpu_state)
        A._vecs.clear()
        self.env = mock.patch.dict("os.environ", {A.SERVER_ENV: cpu_url, A.GPU_ENV: gpu_url, A.GPU_WAIT_ENV: "0"})
        self.env.start()
        self.sleep = mock.patch.object(A.time, "sleep")
        self.sleep.start()

    def tearDown(self):
        self.sleep.stop()
        self.env.stop()
        self.cpu.shutdown()
        self.gpu.shutdown()

    def test_uses_gpu_when_ready(self):
        A.begin_embed_route()
        A._embed(["a", "bb", "ccc"], "m")

        self.assertEqual(A.embed_route_report(), {"devices": {"cuda": 3}, "fallback": None})
        self.assertEqual(self.cpu_state.get("posts", 0), 0)

    def test_falls_back_to_cpu_when_gpu_not_ready(self):
        self.gpu_state["healthy"] = False
        A.begin_embed_route()
        A._embed(["a", "bb"], "m")

        self.assertEqual(A.embed_route_report(), {"devices": {"cpu": 2}, "fallback": "gpu_not_ready"})
        self.assertEqual(self.gpu_state.get("posts", 0), 0)

    def test_waits_for_gpu_until_deadline(self):
        self.gpu_state["healthy"] = False
        ticks = iter([0, 5, 11, 100])
        with mock.patch.dict("os.environ", {A.GPU_WAIT_ENV: "10"}):
            A.begin_embed_route(sleep=lambda s: None, clock=lambda: next(ticks))

        self.assertEqual(A.embed_route_report()["fallback"], "gpu_not_ready")

    def test_switches_to_cpu_when_gpu_dies_midway(self):
        A.begin_embed_route()
        with mock.patch.object(A, "REMOTE_CHUNK", 2):
            A._embed(["a", "bb"], "m")
            self.gpu_state["down"] = True
            got = A._embed(["ccc", "dddd", "eeeee"], "m")

        self.assertEqual(got[:, 0].tolist(), [3, 4, 5])
        self.assertEqual(A.embed_route_report(), {"devices": {"cuda": 2, "cpu": 3}, "fallback": "gpu_failed"})

    def test_without_gpu_url_uses_cpu_only(self):
        with mock.patch.dict("os.environ", {A.GPU_ENV: ""}):
            A.begin_embed_route()
            A._embed(["a"], "m")

        self.assertEqual(A.embed_route_report(), {"devices": {"cpu": 1}, "fallback": None})


if __name__ == "__main__":
    unittest.main()
