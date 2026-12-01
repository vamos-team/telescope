"""D7 백엔드(`skala3-telescope/jupeter-kv-injection`의 `d7/`). 명세 1.0 입력 → 명세 1.0 출력.

모델 코드(`code/`)는 저장소에 복사하지 않고 가중치와 같은 커밋에서 받아 그대로 import한다(학습 코드와 서빙 코드가
어긋나지 않게). 베이스 LLM(Kanana)과 문장 임베더도 커밋을 고정해 받은 로컬 경로로 넘긴다.
"""

import functools
import importlib
import os
import sys
from typing import Any

from prediction.schema import PredictionInput, PredictionOutput

DEFAULT_REPO = "skala3-telescope/jupeter-kv-injection"
DEFAULT_REVISION = "8fd5abc29a6626044e18c691146319a2b9a48dcd"
DEFAULT_BASE_MODEL = "kakaocorp/kanana-1.5-2.1b-base"
DEFAULT_BASE_REVISION = "83fdd4426138b2becb3b33197126de2e4f5dfcd3"
# 학습 때 쓴 v2.1. htca 백엔드(predictor.py)와 같은 커밋이다
EMBED_MODEL = "skala3-telescope/kf_deberta_ft-finale"
EMBED_REVISION = "7dbdb04d3160a185b40ddcce1ccffb9bb328d7aa"

_HEADS_MSG = "not a multiple of the number of attention heads"


def allow_explicit_head_dim() -> None:
    """transformers 5.x의 설정 검사가 head_dim을 명시한 Llama(Kanana: hidden 1792, 헤드 24, head_dim 128)를 거절한다.

    head_dim이 설정에 있을 때 그 한 가지 오류만 넘기고, 다른 검사 오류는 그대로 낸다. 4.x에서는 같은 설정이 그대로 읽힌다.
    """
    from transformers import LlamaConfig

    if getattr(LlamaConfig.validate, "_allows_head_dim", False):
        return
    original = LlamaConfig.validate

    def validate(self: Any) -> None:
        try:
            original(self)
        except Exception as e:  # huggingface_hub StrictDataclassClassValidationError
            if _HEADS_MSG not in str(e) or not getattr(self, "head_dim", None):
                raise

    validate._allows_head_dim = True  # type: ignore[attr-defined]
    LlamaConfig.validate = validate


class D7Backend:
    def __init__(self, predictor: Any, info: dict[str, str]) -> None:
        self._p = predictor
        self._info = info

    @classmethod
    def load(
        cls,
        repo: str | None = None,
        revision: str | None = None,
        base_model: str | None = None,
        base_revision: str | None = None,
    ) -> "D7Backend":
        """코드·가중치·베이스 LLM·임베더를 커밋 고정으로 받는다. 인자가 없으면 환경변수, 그다음 고정 기본값."""
        from huggingface_hub import snapshot_download

        repo = repo or os.environ.get("PREDICTION_D7_REPO") or DEFAULT_REPO
        revision = revision or os.environ.get("PREDICTION_D7_REVISION") or DEFAULT_REVISION
        base_model = base_model or os.environ.get("PREDICTION_D7_BASE_MODEL") or DEFAULT_BASE_MODEL
        base_revision = base_revision or os.environ.get("PREDICTION_D7_BASE_REVISION") or DEFAULT_BASE_REVISION

        root = snapshot_download(repo, revision=revision, allow_patterns=["code/*", "d7/*"])
        base_path = snapshot_download(base_model, revision=base_revision)
        embed_path = snapshot_download(EMBED_MODEL, revision=EMBED_REVISION)

        allow_explicit_head_dim()
        code_dir = os.path.join(root, "code")
        if code_dir not in sys.path:
            sys.path.insert(0, code_dir)  # D7 코드는 kvmodel·d5model·d7을 최상위 모듈로 import한다
        predict_mod = importlib.import_module("d7.predict")
        # D7 Embedder는 저장소 이름으로 받는다. 같은 커밋의 로컬 경로를 첫 인자로 고정한다
        predict_mod.Embedder = functools.partial(predict_mod.Embedder, embed_path)

        predictor = predict_mod.D7Predictor.load(os.path.join(root, "d7"), model=base_path)
        info = {"name": repo, "revision": revision, "embed_model": EMBED_MODEL, "embed_revision": EMBED_REVISION}
        return cls(predictor, info)

    def predict(self, inp: PredictionInput | dict[str, Any]) -> PredictionOutput:
        if not isinstance(inp, PredictionInput):
            inp = PredictionInput.model_validate(inp)
        # D7은 자기 사본의 명세 클래스로 검증한다. 내용이 같으므로 dict로 넘기고 우리 클래스로 다시 읽는다
        raw = self._p.predict(inp.model_dump(mode="json"))
        out = PredictionOutput.model_validate(raw.model_dump())
        return out.model_copy(update={"model": out.model.model_copy(update=self._info)})
