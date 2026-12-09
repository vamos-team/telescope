import time

from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from starlette.types import ASGIApp, Message, Receive, Scope, Send

METRICS_PATH = "/metrics"

_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60)


REQUESTS = Counter("http_server_requests_total", "HTTP 요청 수", ("method", "route", "status"))
DURATION = Histogram(
    "http_server_request_duration_seconds", "HTTP 요청 처리 시간", ("method", "route"), buckets=_BUCKETS
)
IN_FLIGHT = Gauge("http_server_requests_in_flight", "처리 중인 HTTP 요청 수")


def _route_label(scope: Scope) -> str:
    route = scope.get("route")
    path = getattr(route, "path", None)
    if path:
        return path
    return "/mcp" if scope.get("path", "").startswith("/mcp") else "unmatched"


class MetricsMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("path") == METRICS_PATH:
            await self.app(scope, receive, send)
            return

        status_code = 500
        started = time.perf_counter()
        IN_FLIGHT.inc()

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            IN_FLIGHT.dec()
            route = _route_label(scope)
            method = scope["method"]
            DURATION.labels(method, route).observe(time.perf_counter() - started)
            REQUESTS.labels(method, route, str(status_code)).inc()


def install_metrics(app: FastAPI) -> None:
    app.add_middleware(MetricsMiddleware)

    @app.get(METRICS_PATH, include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


EMBED_TEXTS = Counter("model_embed_texts_total", "임베딩한 문장 수", ("model", "device"))
EMBED_SECONDS = Histogram("model_embed_seconds", "임베딩 요청 처리 시간", ("model", "device"), buckets=_BUCKETS)
PREDICT_SECONDS = Histogram("model_predict_seconds", "예측 요청 처리 시간", ("device",), buckets=_BUCKETS)
PREDICT_LEVERS_SECONDS = Histogram("model_predict_levers_seconds", "레버 묶음 예측 요청 처리 시간", ("device",), buckets=_BUCKETS)
PREDICT_LEVERS = Counter("model_predict_levers_total", "레버 묶음 예측으로 돌린 레버 수", ("device",))


def _cuda_bytes(fn: str) -> float:
    try:
        import torch
        return float(getattr(torch.cuda, fn)()) if torch.cuda.is_available() else 0.0
    except Exception:
        return 0.0


Gauge("model_gpu_memory_allocated_bytes", "GPU 메모리 사용량(GPU가 없으면 0)").set_function(lambda: _cuda_bytes("memory_allocated"))
Gauge("model_gpu_memory_reserved_bytes", "GPU 메모리 예약량(GPU가 없으면 0)").set_function(lambda: _cuda_bytes("memory_reserved"))
