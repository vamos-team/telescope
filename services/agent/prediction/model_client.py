"""모델 서빙(`services/model-server`) 호출. 예측과 질의 임베딩이 모두 이곳을 거친다. 주소는 `MODEL_SERVER_URL`."""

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


class ModelServerError(RuntimeError):
    pass


class ModelServerClient:
    def __init__(self, base_url: str) -> None:
        self._base = base_url.rstrip("/")

    @classmethod
    def from_env(cls) -> "ModelServerClient":
        url = (os.environ.get("MODEL_SERVER_URL") or "").strip()
        if not url:
            raise ValueError("MODEL_SERVER_URL이 비어 있습니다.")
        return cls(url)

    def embed(self, model: str, revision: str | None, texts: list[str]) -> list[list[float]]:
        body = self._post("/embed", {"model": model, "revision": revision, "texts": texts}, EMBED_TIMEOUT)
        rows, dim = body["shape"]
        flat = array.array("f")
        flat.frombytes(base64.b64decode(body["vectors"]))
        return [flat[i * dim:(i + 1) * dim].tolist() for i in range(rows)]

    def predict(self, inp: PredictionInput | dict[str, Any]) -> PredictionOutput:
        if not isinstance(inp, PredictionInput):
            inp = PredictionInput.model_validate(inp)
        body = self._post("/predict", {"input": inp.model_dump(mode="json")}, PREDICT_TIMEOUT)
        out = PredictionOutput.model_validate(body["output"])
        model = ModelInfo(**body["model"], warnings=out.model.warnings)
        return out.model_copy(update={"model": model})

    def _post(self, path: str, payload: dict[str, Any], timeout: int) -> dict[str, Any]:
        data = json.dumps(payload).encode()
        last: Exception | None = None
        for attempt in range(RETRIES):
            try:
                req = urllib.request.Request(self._base + path, data=data, headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=timeout) as res:
                    return json.loads(res.read())
            except urllib.error.HTTPError as e:
                if e.code < 500:
                    raise ModelServerError(f"모델 서빙이 요청을 거절했습니다: {path} {e.code}") from e
                last = e
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                last = e
            time.sleep(2 ** attempt)
        raise ModelServerError(f"모델 서빙 호출에 실패했습니다: {path} ({type(last).__name__})") from last
