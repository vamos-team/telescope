"""모델 서빙(`services/model-server`) 호출. 예측과 질의 임베딩이 모두 이곳을 거친다. 주소는 `MODEL_SERVER_URL`.
`MODEL_SERVER_GPU_URL`이 있고 그쪽 /health가 응답하면 GPU 서빙으로 보내고, 아니면 CPU 서빙으로 보낸다."""

import array
import base64
import json
import os
import time
import urllib.error
import urllib.request
from typing import Any

from prediction.schema import ModelInfo, PredictionInput, PredictionOutput

EMBED_TIMEOUT = 120
PREDICT_TIMEOUT = 300
RETRIES = 3
GPU_CHECK_SECONDS = 30.0
GPU_HEALTH_TIMEOUT = 2


class ModelServerError(RuntimeError):
    def __init__(self, message: str, client_error: bool = False) -> None:
        super().__init__(message)
        self.client_error = client_error


class ModelServerClient:
    def __init__(self, base_url: str, gpu_url: str | None = None, gpu_check_seconds: float = GPU_CHECK_SECONDS,
                 clock=time.monotonic) -> None:
        self._base = base_url.rstrip("/")
        self._gpu = gpu_url.rstrip("/") if gpu_url else None
        self._gpu_check_seconds = gpu_check_seconds
        self._clock = clock
        self._gpu_ok = False
        self._gpu_checked: float | None = None
        self.last_device: str | None = None

    @classmethod
    def from_env(cls) -> "ModelServerClient":
        url = (os.environ.get("MODEL_SERVER_URL") or "").strip()
        if not url:
            raise ValueError("MODEL_SERVER_URL이 비어 있습니다.")
        return cls(url, (os.environ.get("MODEL_SERVER_GPU_URL") or "").strip() or None)

    def embed(self, model: str, revision: str | None, texts: list[str]) -> list[list[float]]:
        body = self._post("/embed", {"model": model, "revision": revision, "texts": texts}, EMBED_TIMEOUT)
        self.last_device = body.get("device")
        rows, dim = body["shape"]
        flat = array.array("f")
        flat.frombytes(base64.b64decode(body["vectors"]))
        return [flat[i * dim:(i + 1) * dim].tolist() for i in range(rows)]

    def predict(self, inp: PredictionInput | dict[str, Any]) -> PredictionOutput:
        if not isinstance(inp, PredictionInput):
            inp = PredictionInput.model_validate(inp)
        body = self._post("/predict", {"input": inp.model_dump(mode="json")}, PREDICT_TIMEOUT)
        self.last_device = body.get("device")
        out = PredictionOutput.model_validate(body["output"])
        model = ModelInfo(**body["model"], warnings=out.model.warnings)
        return out.model_copy(update={"model": model})

    def _gpu_ready(self) -> bool:
        if not self._gpu:
            return False
        now = self._clock()
        if self._gpu_checked is None or now - self._gpu_checked >= self._gpu_check_seconds:
            self._gpu_checked = now
            try:
                with urllib.request.urlopen(self._gpu + "/health", timeout=GPU_HEALTH_TIMEOUT) as res:
                    self._gpu_ok = res.status == 200
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
                self._gpu_ok = False
        return self._gpu_ok

    def _post(self, path: str, payload: dict[str, Any], timeout: int) -> dict[str, Any]:
        data = json.dumps(payload).encode()
        if self._gpu_ready():
            try:
                return self._send(self._gpu + path, path, data, timeout, 1)
            except ModelServerError as e:
                if e.client_error:
                    raise
                self._gpu_ok = False
        return self._send(self._base + path, path, data, timeout, RETRIES)

    def _send(self, url: str, path: str, data: bytes, timeout: int, attempts: int) -> dict[str, Any]:
        last: Exception | None = None
        for attempt in range(attempts):
            try:
                req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=timeout) as res:
                    return json.loads(res.read())
            except urllib.error.HTTPError as e:
                if e.code < 500:
                    raise ModelServerError(f"모델 서빙이 요청을 거절했습니다: {path} {e.code}", client_error=True) from e
                last = e
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                last = e
            if attempt + 1 < attempts:
                time.sleep(2 ** attempt)
        raise ModelServerError(f"모델 서빙 호출에 실패했습니다: {path} ({type(last).__name__})") from last
