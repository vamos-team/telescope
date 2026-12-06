import base64
import logging
import time
from contextlib import asynccontextmanager
from typing import Any

import numpy as np
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from embedder import Embedders
from jupeter import JupeterBackend
from metrics import EMBED_SECONDS, EMBED_TEXTS, PREDICT_SECONDS, install_metrics
from model_pins import read_file

log = logging.getLogger(__name__)

MAX_TEXTS = 20000


class EmbedRequest(BaseModel):
    model: str = Field(min_length=1)
    revision: str | None = None
    texts: list[str] = Field(max_length=MAX_TEXTS)


class PredictRequest(BaseModel):
    input: dict[str, Any]


def create_app(embedders: Embedders | None = None, predictor: JupeterBackend | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.embedders = embedders or Embedders()
        app.state.predictor = predictor or JupeterBackend.load(device=app.state.embedders.device)
        pins = read_file()
        app.state.embedders.encode(pins.embed_model, pins.embed_revision, ["warmup"])
        log.info("모델 서빙 준비 완료: device=%s", app.state.embedders.device)
        yield

    app = FastAPI(title="telescope-model-server", lifespan=lifespan)
    install_metrics(app)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/embed")
    def embed(req: EmbedRequest) -> dict[str, Any]:
        emb: Embedders = app.state.embedders
        started = time.perf_counter()
        vectors = np.ascontiguousarray(emb.encode(req.model, req.revision, req.texts), dtype=np.float32)
        EMBED_SECONDS.labels(req.model, emb.device).observe(time.perf_counter() - started)
        EMBED_TEXTS.labels(req.model, emb.device).inc(len(req.texts))
        shape = list(vectors.shape) if vectors.size else [len(req.texts), 0]
        return {
            "model": req.model,
            "revision": req.revision,
            "device": emb.device,
            "shape": shape,
            "vectors": base64.b64encode(vectors.tobytes()).decode("ascii"),
        }

    @app.post("/predict")
    def predict(req: PredictRequest) -> dict[str, Any]:
        backend: JupeterBackend = app.state.predictor
        started = time.perf_counter()
        try:
            output = backend.predict(req.input)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
        PREDICT_SECONDS.labels(backend.device).observe(time.perf_counter() - started)
        return {"output": output, "model": backend.info, "device": backend.device}

    return app


app = create_app()
