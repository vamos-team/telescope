"""MODEL_SERVER_URL이 있으면 항목 매칭 임베딩이 모델 서빙의 /embed로 간다."""
import base64
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

import numpy as np

import sys

import parsers  # noqa: F401  (패키지 이름 align이 함수로 가려지므로 모듈은 sys.modules에서 꺼낸다)

A = sys.modules["parsers.align"]


class _Handler(BaseHTTPRequestHandler):
    requests: list[dict] = []
    fail_first = 0

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).requests.append(body)
        if type(self).fail_first > 0:
            type(self).fail_first -= 1
            self.send_response(503)
            self.end_headers()
            return
        vec = np.array([[len(t), 1 / 3, 0.1] for t in body["texts"]], dtype=np.float32)
        out = json.dumps({"shape": list(vec.shape), "vectors": base64.b64encode(vec.tobytes()).decode()}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *args):
        pass


class EmbedRemoteTest(unittest.TestCase):
    def setUp(self):
        _Handler.requests, _Handler.fail_first = [], 0
        self.server = HTTPServer(("127.0.0.1", 0), _Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        A._vecs.clear()
        self.env = mock.patch.dict("os.environ", {A.SERVER_ENV: self.url})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.server.shutdown()

    def test_texts_go_to_server_in_one_request_with_pinned_revision(self):
        got = A._embed(["영업이익", "매출액", "영업이익"], "skala3-telescope/kf_deberta_ft-finale")

        self.assertEqual(len(_Handler.requests), 1)
        self.assertEqual(_Handler.requests[0]["texts"], ["영업이익", "매출액"])
        self.assertEqual(_Handler.requests[0]["revision"], A.DEFAULT_REVISIONS["skala3-telescope/kf_deberta_ft-finale"])
        self.assertEqual(got.shape, (3, 3))
        self.assertTrue(np.array_equal(got[0], got[2]))
        self.assertEqual(got.dtype, np.float32)

    def test_same_text_is_not_requested_twice(self):
        A._embed(["영업이익"], "m")
        A._embed(["영업이익", "매출액"], "m")

        self.assertEqual([r["texts"] for r in _Handler.requests], [["영업이익"], ["매출액"]])

    def test_large_input_is_split_by_chunk_size(self):
        with mock.patch.object(A, "REMOTE_CHUNK", 2):
            got = A._embed(["a", "bb", "ccc", "dddd", "eeeee"], "m")

        self.assertEqual([len(r["texts"]) for r in _Handler.requests], [2, 2, 1])
        self.assertEqual(got[:, 0].tolist(), [1, 2, 3, 4, 5])

    def test_retries_when_server_is_temporarily_unavailable(self):
        _Handler.fail_first = 2
        with mock.patch.object(A.time, "sleep"):
            got = A._embed(["a"], "m")

        self.assertEqual(len(_Handler.requests), 3)
        self.assertEqual(got.shape, (1, 3))

    def test_gives_up_after_retries(self):
        _Handler.fail_first = 99
        with mock.patch.object(A.time, "sleep"), self.assertRaises(RuntimeError):
            A._embed(["a"], "m")


if __name__ == "__main__":
    unittest.main()
