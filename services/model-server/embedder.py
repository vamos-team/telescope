import os
import threading
from typing import Any

import numpy as np

from jupeter import pick_device

MAX_SEQ_LENGTH = 256
BATCH_SIZE = 32


class Embedders:
    def __init__(self, device: str | None = None) -> None:
        self.device = device or pick_device()
        self._models: dict[tuple[str, str | None], Any] = {}
        self._lock = threading.Lock()
        self._run_lock = threading.Lock()

    def encode(self, model: str, revision: str | None, texts: list[str]) -> np.ndarray:
        m = self._model(model, revision)
        kw = {"prompt_name": "query"} if (getattr(m, "prompts", None) or {}).get("query") else {}
        with self._run_lock:
            vectors = m.encode(texts, batch_size=BATCH_SIZE, normalize_embeddings=True, show_progress_bar=False, **kw)
        return np.asarray(vectors, dtype=np.float32)

    def _model(self, model: str, revision: str | None) -> Any:
        key = (model, revision)
        with self._lock:
            if key not in self._models:
                self._models[key] = self._load(model, revision)
            return self._models[key]

    def _load(self, model: str, revision: str | None) -> Any:
        from huggingface_hub import snapshot_download
        from sentence_transformers import SentenceTransformer

        token = os.environ.get("HF_TOKEN") or None
        path = model
        parts = model.split("/")
        if not os.path.exists(model):
            if len(parts) >= 3:
                repo, sub = "/".join(parts[:2]), "/".join(parts[2:])
                path = os.path.join(snapshot_download(repo, revision=revision, allow_patterns=[f"{sub}/*"], token=token), sub)
            else:
                path = snapshot_download(model, revision=revision, token=token)
        m = SentenceTransformer(path, device=self.device)
        m.max_seq_length = MAX_SEQ_LENGTH
        return m
