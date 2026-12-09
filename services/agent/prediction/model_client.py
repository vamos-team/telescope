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

from opentelemetry.propagate import inject

from prediction.schema import Lever, ModelInfo, PredictionInput, PredictionOutput

EMBED_TIMEOUT = 120
PREDICT_TIMEOUT = 300
RETRIES = 3
GPU_CHECK_SECONDS = 30.0
GPU_HEALTH_TIMEOUT = 2


class ModelServerError(RuntimeError):
    def __init__(self, message: str, client_error: bool = False, status: int | None = None) -> None:
        super().__init__(message)
        self.client_error = client_error
        self.status = status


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

    def embed(
        self, model: str, revision: str | None, texts: list[str], *, timeout: float | None = None
    ) -> list[list[float]]:
        if timeout is not None and timeout <= 0:
            raise TimeoutError("남은 시간 예산을 넘겼습니다.")
        deadline_at = None if timeout is None else self._clock() + timeout
        eff_timeout = EMBED_TIMEOUT if timeout is None else min(EMBED_TIMEOUT, timeout)
        body = self._post("/embed", {"model": model, "revision": revision, "texts": texts}, eff_timeout,
                          deadline_at=deadline_at)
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

    def predict_levers(self, inp: PredictionInput | dict[str, Any], levers: list[Lever]) -> list[PredictionOutput]:
        """같은 입력에 레버만 바꾼 예측 여러 개를 한 번에 받는다. 결과는 레버 순서와 같다.
        서버에 묶음 경로가 없으면(404) 레버마다 `/predict`를 부른다."""
        if not isinstance(inp, PredictionInput):
            inp = PredictionInput.model_validate(inp)
        try:
            body = self._post("/predict/levers", {"input": inp.model_dump(mode="json"),
                                                  "levers": [lever.model_dump(mode="json") for lever in levers]},
                              PREDICT_TIMEOUT)
        except ModelServerError as e:
            if e.status != 404:
                raise
            # 묶음 경로가 없는 이전 이미지(손으로 띄운 GPU 서버 등)면 레버마다 단건으로 부른다. 결과는 같고 느리다
            return [self.predict(inp.model_copy(update={"lever": lever})) for lever in levers]
        self.last_device = body.get("device")
        outs = [PredictionOutput.model_validate(o) for o in body["outputs"]]
        if len(outs) != len(levers):
            raise ModelServerError(f"모델 서빙이 레버 {len(levers)}개에 결과 {len(outs)}개를 돌려줬습니다.")
        return [o.model_copy(update={"model": ModelInfo(**body["model"], warnings=o.model.warnings)}) for o in outs]

    def _gpu_ready(self, deadline_at: float | None = None) -> bool:
        if not self._gpu:
            return False
        now = self._clock()
        if self._gpu_checked is None or now - self._gpu_checked >= self._gpu_check_seconds:
            health_timeout: float = GPU_HEALTH_TIMEOUT
            if deadline_at is not None:
                remaining = deadline_at - now
                if remaining <= 0:
                    return False
                health_timeout = min(GPU_HEALTH_TIMEOUT, remaining)
            self._gpu_checked = now
            try:
                with urllib.request.urlopen(self._gpu + "/health", timeout=health_timeout) as res:
                    self._gpu_ok = res.status == 200
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
                self._gpu_ok = False
        return self._gpu_ok

    def _post(
        self, path: str, payload: dict[str, Any], timeout: float, *, deadline_at: float | None = None
    ) -> dict[str, Any]:
        data = json.dumps(payload).encode()
        if self._gpu_ready(deadline_at):
            try:
                return self._send(self._gpu + path, path, data, timeout, 1, deadline_at=deadline_at)
            except ModelServerError as e:
                if e.client_error:
                    raise
                self._gpu_ok = False
        return self._send(self._base + path, path, data, timeout, RETRIES, deadline_at=deadline_at)

    def _send(
        self, url: str, path: str, data: bytes, timeout: float, attempts: int, *, deadline_at: float | None = None
    ) -> dict[str, Any]:
        last: Exception | None = None
        for attempt in range(attempts):
            req_timeout = timeout
            if deadline_at is not None:
                remaining = deadline_at - self._clock()
                if remaining <= 0:
                    raise TimeoutError("남은 시간 예산을 넘겼습니다.")
                req_timeout = min(timeout, remaining)
            try:
                headers = {"Content-Type": "application/json"}
                inject(headers)
                req = urllib.request.Request(url, data=data, headers=headers)
                with urllib.request.urlopen(req, timeout=req_timeout) as res:
                    return json.loads(res.read())
            except urllib.error.HTTPError as e:
                if e.code < 500:
                    raise ModelServerError(f"모델 서빙이 요청을 거절했습니다: {path} {e.code}", client_error=True,
                                       status=e.code) from e
                last = e
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                last = e
            if deadline_at is not None and deadline_at - self._clock() <= 0:
                raise TimeoutError("남은 시간 예산을 넘겼습니다.") from last
            if attempt + 1 < attempts:
                backoff = 2 ** attempt
                if deadline_at is not None and deadline_at - self._clock() <= backoff:
                    raise TimeoutError("남은 시간 예산을 넘겼습니다.") from last
                time.sleep(backoff)
        raise ModelServerError(f"모델 서빙 호출에 실패했습니다: {path} ({type(last).__name__})") from last
