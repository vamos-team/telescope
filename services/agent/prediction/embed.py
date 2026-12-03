"""문서 검색 질의 임베딩. retrieval에는 임베딩 모델이 없어서 agent가 질의를 벡터로 바꿔 넘긴다.

질의는 그 판의 공용 문서 조각을 만든 모델(`ctx.data_version.embed` = `모델@커밋`)로 만든다. 조각을 만든 적재 코드
(`services/ingestion-worker/parsers/align.py`의 `_embed`)와 같은 방식으로 부른다: 최대 256토큰, 정규화,
모델에 질의 앞머리(`prompts["query"]`)가 있으면 그것을 쓴다. 다르면 같은 모델이어도 벡터가 어긋난다.

예측모델(Jupeter)의 문장 임베더와 같은 모델이어도 인스턴스를 나눈다. 예측모델 쪽 설정(최대 길이 등)을 바꾸지 않기 위해서다.
"""

import os
import threading
from typing import Any

MAX_SEQ_LENGTH = 256


def parse_embed(embed: str) -> tuple[str, str | None]:
    """`모델@커밋` → (모델, 커밋). 커밋이 비면 None."""
    model, _, revision = embed.rpartition("@")
    if not model:
        return embed, None
    return model, revision or None


class QueryEmbedder:
    """`모델@커밋`마다 한 번만 올려 둔다. 여러 작업 스레드가 함께 쓴다."""

    def __init__(self, device: str | None = None) -> None:
        self._device = device
        self._models: dict[str, Any] = {}
        self._lock = threading.Lock()

    def encode(self, embed: str, texts: list[str]) -> list[list[float]]:
        m = self._model(embed)
        kw = {"prompt_name": "query"} if (getattr(m, "prompts", None) or {}).get("query") else {}
        vectors = m.encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False, **kw)
        return [[float(x) for x in v] for v in vectors]

    def _model(self, embed: str) -> Any:
        with self._lock:
            if embed not in self._models:
                self._models[embed] = self._load(embed)
            return self._models[embed]

    def _load(self, embed: str) -> Any:
        from huggingface_hub import snapshot_download
        from sentence_transformers import SentenceTransformer

        from prediction.jupeter import pick_device

        model, revision = parse_embed(embed)
        token = os.environ.get("HF_TOKEN") or None
        path = model
        parts = model.split("/")
        if not os.path.exists(model):
            if len(parts) >= 3:  # "기관/저장소/하위폴더": 그 폴더만 받는다(적재 코드와 같은 규칙)
                repo, sub = "/".join(parts[:2]), "/".join(parts[2:])
                path = os.path.join(snapshot_download(repo, revision=revision, allow_patterns=[f"{sub}/*"], token=token), sub)
            else:
                path = snapshot_download(model, revision=revision, token=token)
        m = SentenceTransformer(path, device=self._device or pick_device())
        m.max_seq_length = MAX_SEQ_LENGTH
        return m
