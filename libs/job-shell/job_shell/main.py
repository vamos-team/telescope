import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from job_shell.config import Settings
from job_shell.db import init_db
from job_shell.jobs.models import JobType
from job_shell.jobs.registry import PipelineRegistry, build_file_source, build_registry
from job_shell.jobs.repository import JobRepository
from job_shell.jobs.router import router as jobs_router
from job_shell.llm_test import router as llm_test_router
from job_shell.news import router as news_router
from job_shell.jobs.service import JobService, UnsupportedJobTypeError
from job_shell.jobs.worker import JobWorker, WorkerUnavailableError
from job_shell.kafka.intake import KafkaIntake
from job_shell.metrics import install_metrics
from job_shell.tracing import install_tracing

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, registry: PipelineRegistry | None = None) -> FastAPI:
    """settings·registry는 테스트에서 주입한다. 생략하면 환경변수와 설정(PIPELINE_MODE)에 맞는 파이프라인을 쓴다."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        resolved = settings or Settings()
        logging.basicConfig(level=resolved.log_level)

        init_db(resolved.db_path)
        repository = JobRepository(resolved.db_path)
        worker = JobWorker(
            repository,
            registry or build_registry(resolved),
            resolved.max_concurrent_jobs,
            shutdown_timeout=resolved.shutdown_timeout_seconds,
            store_retry_attempts=resolved.store_retry_attempts,
            store_retry_delay=resolved.store_retry_delay_seconds,
            pending_retry_interval=resolved.pending_retry_interval_seconds,
            time_limits={
                JobType.ANALYSIS: resolved.analysis_timeout_seconds,
                JobType.PREDICTION: resolved.prediction_timeout_seconds,
                JobType.CARD_PLAN: resolved.card_plan_timeout_seconds,
                JobType.EVALUATION: resolved.evaluation_timeout_seconds,
                JobType.SUMMARY: resolved.summary_timeout_seconds,
                JobType.ANALYST_VIEW: resolved.analyst_view_timeout_seconds,
                JobType.ANALYST_INSIGHT: resolved.analyst_insight_timeout_seconds,
                JobType.REPORT: resolved.report_timeout_seconds,
                JobType.DATA_SYNC: resolved.data_sync_timeout_seconds,
            },
            dedicated={JobType.CARD_PLAN: resolved.card_plan_concurrent_jobs,
                       JobType.SUMMARY: resolved.summary_concurrent_jobs,
                       JobType.ANALYST_VIEW: resolved.analyst_view_concurrent_jobs,
                       JobType.ANALYST_INSIGHT: resolved.analyst_insight_concurrent_jobs,
                       JobType.REPORT: resolved.report_concurrent_jobs},
        )
        service = JobService(repository, worker)
        service.fail_interrupted_jobs()
        # Kafka로 받는 작업 종류가 있을 때만 소비자를 띄운다(#214). 없으면 지금처럼 HTTP로만 받는다
        intake = KafkaIntake(resolved, worker, build_file_source(resolved)) if resolved.kafka_job_type_list else None

        app.state.settings = resolved
        app.state.worker = worker
        app.state.job_service = service
        worker.start()
        if intake is not None:
            intake.start()
        try:
            yield
        finally:
            # 새 요청을 먼저 막고, 실행 중 작업을 기다린 뒤(끝난 것은 커밋), 남은 발행을 멈추고 소비자를 닫는다
            if intake is not None:
                intake.stop_intake()
            await worker.stop()
            if intake is not None:
                await intake.close()

    app = FastAPI(title="telescope-ai-server", lifespan=lifespan)
    app.include_router(jobs_router)
    app.include_router(news_router)
    app.include_router(llm_test_router)
    install_metrics(app)
    install_tracing(app)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        # 기본 응답은 요청 입력값(input)을 그대로 되돌려준다. 위치·사유만 남긴다
        errors = [{"loc": e.get("loc"), "type": e.get("type"), "msg": e.get("msg")} for e in exc.errors()]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=jsonable_encoder({"detail": errors}),
        )

    @app.exception_handler(WorkerUnavailableError)
    async def worker_unavailable_handler(request: Request, exc: WorkerUnavailableError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "서버가 작업을 받을 수 없는 상태입니다."},
        )

    @app.exception_handler(UnsupportedJobTypeError)
    async def unsupported_job_type_handler(request: Request, exc: UnsupportedJobTypeError) -> JSONResponse:
        # backend는 시작 호출의 4xx/5xx를 모두 markFailed로 끝낸다(ai-contract 2.5)
        return JSONResponse(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            content={"detail": "아직 지원하지 않는 작업입니다."},
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("처리하지 못한 오류: %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "서버 내부 오류가 발생했습니다."},
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
