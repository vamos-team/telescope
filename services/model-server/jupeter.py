import os
import sys
from typing import Any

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


class JupeterBackend:
    def __init__(self, predictor: Any, info: dict[str, str], device: str) -> None:
        self._p = predictor
        self.info = info
        self.device = device

    @classmethod
    def load(cls, pins: ModelPins | None = None, device: str | None = None) -> "JupeterBackend":
        from sentence_transformers import SentenceTransformer

        pins = pins or read_file()
        device = device or pick_device()

        root, embed_path = download(pins)
        if root not in sys.path:
            sys.path.insert(0, root)
        from jupeter_v1.inference import JupeterV1Predictor

        predictor = JupeterV1Predictor(
            ckpt_path=os.path.join(root, CHECKPOINT_FILE),
            embed_model_id=pins.embed_model,
            device=device,
            embedder=SentenceTransformer(embed_path, device=device),
        )
        info = {"name": pins.repo, "revision": pins.revision, "embed_model": pins.embed_model, "embed_revision": pins.embed_revision}
        return cls(predictor, info, device)

    def predict(self, payload: dict[str, Any]) -> dict[str, Any]:
        from jupeter_v1.schema import PredictionInput

        raw = self._p.predict(PredictionInput.model_validate(payload))
        return raw.model_dump(mode="json")
