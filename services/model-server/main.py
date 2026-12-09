import asyncio
import base64
import logging
import os
import signal
import time
from contextlib import asynccontextmanager
from typing import Any

import numpy as np
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from embedder import Embedders
from jupeter import JupeterBackend
from metrics import EMBED_SECONDS, EMBED_TEXTS, PREDICT_LEVERS, PREDICT_LEVERS_SECONDS, PREDICT_SECONDS, install_metrics
from model_pins import read_file
from tracing import install_tracing

log = logging.getLogger(__name__)

MAX_TEXTS = 20000
IDLE_ENV = "MODEL_SERVER_IDLE_EXIT_SECONDS"
MAX_LEVERS = 16
WORK_PATHS = ("/embed", "/predict", "/predict/levers")


class EmbedRequest(BaseModel):
    model: str = Field(min_length=1)
    revision: str | None = None
    texts: list[str] = Field(max_length=MAX_TEXTS)


class PredictRequest(BaseModel):
    input: dict[str, Any]


class PredictLeversRequest(BaseModel):
    input: dict[str, Any]
    levers: list[dict[str, Any]] = Field(min_length=1, max_length=MAX_LEVERS)


def idle_seconds_from_env() -> float:
    try:
        return max(float(os.environ.get(IDLE_ENV, "0")), 0.0)
    except ValueError:
        return 0.0


async def _watch_idle(app: FastAPI, idle_seconds: float) -> None:
    while True:
        await asyncio.sleep(min(idle_seconds, 10))
        if app.state.working == 0 and time.monotonic() - app.state.last_work >= idle_seconds:
            log.info("%s초 동안 요청이 없어 종료합니다", idle_seconds)
            os.kill(os.getpid(), signal.SIGTERM)
            return


def create_app(embedders: Embedders | None = None, predictor: JupeterBackend | None = None,
               idle_seconds: float | None = None) -> FastAPI:
    if idle_seconds is None:
        idle_seconds = idle_seconds_from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.embedders = embedders or Embedders()
        app.state.predictor = predictor or JupeterBackend.load(device=app.state.embedders.device)
        pins = read_file()
        app.state.embedders.encode(pins.embed_model, pins.embed_revision, ["warmup"])
        log.info("모델 서빙 준비 완료: device=%s", app.state.embedders.device)
        app.state.last_work = time.monotonic()
        app.state.working = 0
        watcher = _watch_idle(app, idle_seconds) if idle_seconds else None
        task = asyncio.create_task(watcher) if watcher else None
        yield
        if task:
            task.cancel()

    app = FastAPI(title="telescope-model-server", lifespan=lifespan)
    install_metrics(app)
    install_tracing(app)

    @app.middleware("http")
    async def mark_work(request, call_next):
        if request.url.path not in WORK_PATHS:
            return await call_next(request)
        app.state.working += 1
        try:
            return await call_next(request)
        finally:
            app.state.working -= 1
            app.state.last_work = time.monotonic()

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

    @app.post("/predict/levers")
    def predict_levers(req: PredictLeversRequest) -> dict[str, Any]:
        backend: JupeterBackend = app.state.predictor
        started = time.perf_counter()
        try:
            outputs = backend.predict_levers(req.input, req.levers)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
        PREDICT_LEVERS_SECONDS.labels(backend.device).observe(time.perf_counter() - started)
        PREDICT_LEVERS.labels(backend.device).inc(len(outputs))
        return {"outputs": outputs, "model": backend.info, "device": backend.device}

    return app


app = create_app()
