"""Jupeter-v1.1 백엔드(`skala3-telescope/Jupeter-v1.1`). 명세 1.0 입력 → 명세 1.0 출력.

모델 코드(`jupeter_v1/`)는 저장소에 복사하지 않고 가중치와 같은 커밋에서 받아 그대로 import한다(학습 코드와 서빙 코드가
어긋나지 않게). 문장 임베더도 커밋을 고정해 받은 로컬 경로로 넘긴다.
저쪽 코드는 체크포인트를 `torch.load(weights_only=False)`로 읽는다. 팀 저장소의 고정 커밋만 받는 것으로 막는다.
"""

import os
import sys
from typing import Any

from prediction.model_pins import CHECKPOINT_FILE, ModelPins, download, read_file
from prediction.schema import ModelInfo, PredictionInput, PredictionOutput


def pick_device() -> str:
    import torch

    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


class JupeterBackend:
    def __init__(self, predictor: Any, info: dict[str, str]) -> None:
        self._p = predictor
        self._info = info

    @classmethod
    def load(cls, pins: ModelPins | None = None, device: str | None = None) -> "JupeterBackend":
        """코드·가중치·임베더를 커밋 고정으로 받는다. 버전은 services/agent/models.env에서 읽는다."""
        from sentence_transformers import SentenceTransformer

        pins = pins or read_file()
        device = device or pick_device()

        root, embed_path = download(pins)
        if root not in sys.path:
            sys.path.insert(0, root)  # 저쪽 코드는 jupeter_v1을 최상위 패키지로 import한다
        from jupeter_v1.inference import JupeterV1Predictor

        predictor = JupeterV1Predictor(
            ckpt_path=os.path.join(root, CHECKPOINT_FILE),
            embed_model_id=pins.embed_model,
            device=device,
            embedder=SentenceTransformer(embed_path, device=device),
        )
        info = {"name": pins.repo, "revision": pins.revision, "embed_model": pins.embed_model, "embed_revision": pins.embed_revision}
        return cls(predictor, info)

    def predict(self, inp: PredictionInput | dict[str, Any]) -> PredictionOutput:
        if not isinstance(inp, PredictionInput):
            inp = PredictionInput.model_validate(inp)
        # 저쪽은 자기 사본의 명세 클래스로 검증한다. 내용이 같으므로 dict로 넘기고 우리 클래스로 다시 읽는다
        from jupeter_v1.schema import PredictionInput as RemoteInput

        raw = self._p.predict(RemoteInput.model_validate(inp.model_dump(mode="json")))
        out = PredictionOutput.model_validate(raw.model_dump())
        model = ModelInfo(**self._info, warnings=out.model.warnings)
        return out.model_copy(update={"model": model})
