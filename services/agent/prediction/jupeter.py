"""Jupeter-v1.1 백엔드(`skala3-telescope/Jupeter-v1.1`). 명세 1.0 입력 → 명세 1.0 출력.

모델 코드(`jupeter_v1/`)는 저장소에 복사하지 않고 가중치와 같은 커밋에서 받아 그대로 import한다(학습 코드와 서빙 코드가
어긋나지 않게). 문장 임베더도 커밋을 고정해 받은 로컬 경로로 넘긴다.
저쪽 코드는 체크포인트를 `torch.load(weights_only=False)`로 읽는다. 팀 저장소의 고정 커밋만 받는 것으로 막는다.
"""

import os
import sys
from typing import Any

from prediction.schema import ModelInfo, PredictionInput, PredictionOutput

DEFAULT_MODEL_REPO = "skala3-telescope/Jupeter-v1.1"
DEFAULT_MODEL_REVISION = "7d0b3fa1f550b147b6102a10a30c0a605090aa94"
DEFAULT_EMBED_MODEL = "skala3-telescope/kf_deberta_ft-finale"
DEFAULT_EMBED_REVISION = "7dbdb04d3160a185b40ddcce1ccffb9bb328d7aa"
CHECKPOINT_FILE = "best_jupeter_v1.pt"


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
    def load(
        cls,
        repo: str | None = None,
        revision: str | None = None,
        embed_model: str | None = None,
        embed_revision: str | None = None,
        device: str | None = None,
    ) -> "JupeterBackend":
        """코드·가중치·임베더를 커밋 고정으로 받는다. 인자가 없으면 환경변수, 그다음 고정 기본값."""
        from huggingface_hub import snapshot_download
        from sentence_transformers import SentenceTransformer

        repo = repo or os.environ.get("PREDICTION_MODEL_REPO") or DEFAULT_MODEL_REPO
        revision = revision or os.environ.get("PREDICTION_MODEL_REVISION") or DEFAULT_MODEL_REVISION
        embed_model = embed_model or os.environ.get("PREDICTION_EMBED_MODEL") or DEFAULT_EMBED_MODEL
        embed_revision = embed_revision or os.environ.get("PREDICTION_EMBED_REVISION") or DEFAULT_EMBED_REVISION
        device = device or pick_device()

        root = snapshot_download(repo, revision=revision, allow_patterns=["jupeter_v1/*", CHECKPOINT_FILE])
        embed_path = snapshot_download(embed_model, revision=embed_revision)
        if root not in sys.path:
            sys.path.insert(0, root)  # 저쪽 코드는 jupeter_v1을 최상위 패키지로 import한다
        from jupeter_v1.inference import JupeterV1Predictor

        predictor = JupeterV1Predictor(
            ckpt_path=os.path.join(root, CHECKPOINT_FILE),
            embed_model_id=embed_model,
            device=device,
            embedder=SentenceTransformer(embed_path, device=device),
        )
        info = {"name": repo, "revision": revision, "embed_model": embed_model, "embed_revision": embed_revision}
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
