import os
import sys
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from typing import Any, Iterator

from model_pins import CHECKPOINT_FILE, ModelPins, download, read_file


def pick_device() -> str:
    override = os.environ.get("MODEL_SERVER_DEVICE")
    if override:
        return override
    import torch

    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def _fresh(value: Any) -> Any:
    """결과를 호출한 쪽이 바꿔도 저장된 값이 변하지 않게 복사한다(numpy는 copy, torch 텐서는 clone)."""
    for name in ("copy", "clone"):
        fn = getattr(value, name, None)
        if callable(fn):
            return fn()
    return value


class ReusableEmbedder:
    """문장 임베더를 감싼다. `reuse()` 안에서는 같은 문장·옵션의 결과를 다시 계산하지 않고 재사용한다.
    결과 저장소는 ContextVar라 동시에 들어온 다른 요청과 섞이지 않는다. `reuse()` 밖에서는 그대로 통과시킨다."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self._cache: ContextVar[dict | None] = ContextVar("embed_reuse_cache", default=None)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def encode(self, texts: Any, **kwargs: Any) -> Any:
        cache = self._cache.get()
        if cache is None:
            return self._inner.encode(texts, **kwargs)
        key = (tuple(texts), tuple(sorted(kwargs.items())))
        if key not in cache:
            cache[key] = self._inner.encode(texts, **kwargs)
        return _fresh(cache[key])

    @contextmanager
    def reuse(self) -> Iterator[None]:
        token = self._cache.set({})
        try:
            yield
        finally:
            self._cache.reset(token)


class JupeterBackend:
    def __init__(self, predictor: Any, info: dict[str, str], device: str,
                 embedder: ReusableEmbedder | None = None) -> None:
        self._p = predictor
        self.info = info
        self.device = device
        self._embedder = embedder

    @classmethod
    def load(cls, pins: ModelPins | None = None, device: str | None = None) -> "JupeterBackend":
        from sentence_transformers import SentenceTransformer

        pins = pins or read_file()
        device = device or pick_device()

        root, embed_path = download(pins)
        if root not in sys.path:
            sys.path.insert(0, root)
        from jupeter_v1.inference import JupeterV1Predictor

        embedder = ReusableEmbedder(SentenceTransformer(embed_path, device=device))
        predictor = JupeterV1Predictor(
            ckpt_path=os.path.join(root, CHECKPOINT_FILE),
            embed_model_id=pins.embed_model,
            device=device,
            embedder=embedder,
        )
        info = {"name": pins.repo, "revision": pins.revision, "embed_model": pins.embed_model, "embed_revision": pins.embed_revision}
        return cls(predictor, info, device, embedder)

    def predict(self, payload: dict[str, Any]) -> dict[str, Any]:
        from jupeter_v1.schema import PredictionInput

        raw = self._p.predict(PredictionInput.model_validate(payload))
        return raw.model_dump(mode="json")

    def predict_levers(self, payload: dict[str, Any], levers: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """같은 입력에 레버만 바꿔 차례로 예측한다. 레버가 하나라도 틀리면 아무것도 돌리지 않고 ValueError다.
        문장 임베딩은 첫 레버에서 한 번 계산하고 나머지는 재사용한다. 결과는 단건 `predict`와 같다."""
        from jupeter_v1.schema import PredictionInput

        reqs = [PredictionInput.model_validate({**payload, "lever": lever}) for lever in levers]
        with self._embedder.reuse() if self._embedder else nullcontext():
            return [self._p.predict(req).model_dump(mode="json") for req in reqs]
