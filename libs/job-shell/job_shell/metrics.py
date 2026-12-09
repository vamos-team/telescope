import time
from contextvars import ContextVar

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

# 작업 지표(#295). 라벨: job_type(analysis·prediction·card-plan·document-preparation·data-sync),
# lane(shared: 공용 자리, dedicated: 종류별 전용 자리, #579). 값은 이 프로세스(파드) 하나 기준이다.
# 작업은 수 초~수십 분이라 HTTP와 다른 버킷을 쓴다
_JOB_BUCKETS = (0.5, 1, 2.5, 5, 10, 30, 60, 120, 300, 600, 1200, 3600)
JOB_QUEUE_DEPTH = Gauge("job_queue_depth", "큐에서 실행을 기다리는 작업 수", ("lane", "job_type"))
JOB_RUNNING = Gauge("job_running", "실행 중인 작업 수(실행 자리 사용량)", ("lane", "job_type"))
JOB_WAIT = Histogram("job_wait_seconds", "큐에 들어와 실행을 시작하기까지 기다린 시간", ("job_type",), buckets=_JOB_BUCKETS)
JOB_RUN = Histogram("job_run_seconds", "실행을 시작해 결과가 정해지기까지 걸린 시간",
                    ("job_type", "outcome"), buckets=_JOB_BUCKETS)
JOB_HELD_AFTER_TIMEOUT = Histogram(
    "job_slot_held_after_timeout_seconds",
    "실행 시간 상한을 넘겨 실패로 끝낸 뒤 파이프라인이 실제로 끝나 자리를 비우기까지 걸린 시간",
    ("job_type",), buckets=_JOB_BUCKETS)

# LLM 지표. job_type은 워커가 작업마다 정하고, 작업 밖에서 부르면 unknown이다
CURRENT_JOB_TYPE: ContextVar[str] = ContextVar("job_type", default="unknown")
LLM_SECONDS = Histogram("llm_request_seconds", "LLM 호출 시간(클라이언트 재시도 포함)",
                        ("job_type", "model", "outcome"), buckets=_JOB_BUCKETS)
LLM_TOKENS = Counter("llm_tokens_total", "LLM 토큰 수", ("job_type", "model", "kind"))
PREDICTION_REMOVED = Counter("prediction_removed_total", "근거 검사에서 지우거나 비운 항목 수", ("kind",))


def record_llm(model: str, started: float, usage: object = None, failed: bool = False) -> None:
    """started는 time.monotonic. usage는 chat completions와 Responses API 응답의 usage를 모두 받는다."""
    job_type = CURRENT_JOB_TYPE.get()
    LLM_SECONDS.labels(job_type, model, "error" if failed else "ok").observe(time.monotonic() - started)
    for kind, names in (("input", ("prompt_tokens", "input_tokens")), ("output", ("completion_tokens", "output_tokens"))):
        count = next((v for v in (getattr(usage, n, None) for n in names) if isinstance(v, int)), 0)
        if count:
            LLM_TOKENS.labels(job_type, model, kind).inc(count)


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
