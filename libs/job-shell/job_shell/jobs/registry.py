import importlib
import logging
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from job_shell.jobs.datasync import make_data_sync_pipeline, make_s3_downloader, make_s3_uploader
from job_shell.jobs.fake_analysis import (
    fake_analysis_result,
    fake_card_plan_result,
    fake_analyst_insight_result,
    fake_analyst_view_result,
    fake_report_result,
    fake_summary_result,
    fake_evaluation_result,
    fake_prediction_result,
)
from job_shell.jobs.files import FileSource, LocalFileSource, S3FileSource, with_staged_file
from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import JobContext, PipelineError, PipelineFn
from job_shell.jobs.prepared import with_saved_result
from job_shell.jobs.results import REQUIRED_FIELDS, with_result_check

if TYPE_CHECKING:
    from job_shell.config import Settings

logger = logging.getLogger(__name__)

FAKE_DATA_SYNC_MESSAGE = "가짜 모드에서는 재무 데이터를 적재하지 않습니다."


class PipelineRegistry:
    """작업 종류 → 파이프라인 함수 매핑. ai 담당 코드는 register로 붙인다."""

    def __init__(self) -> None:
        self._pipelines: dict[JobType, PipelineFn] = {}

    def register(self, job_type: JobType, fn: PipelineFn) -> None:
        """작업 종류에 파이프라인 함수를 붙인다. 같은 종류를 다시 붙이면 덮어쓴다."""
        self._pipelines[job_type] = fn

    def get(self, job_type: JobType) -> PipelineFn:
        """작업 종류의 파이프라인 함수를 돌려준다. 없으면 KeyError."""
        return self._pipelines[job_type]

    def supports(self, job_type: JobType) -> bool:
        """이 작업 종류에 파이프라인이 붙어 있는지. 없으면 시작 요청을 거절한다."""
        return job_type in self._pipelines


def make_fake_pipeline(mode: str, delay_seconds: float,
                       build: Callable[[JobContext, dict[str, Any]], dict[str, Any]] | None = None) -> PipelineFn:
    """실제 파이프라인이 붙기 전까지 쓰는 가짜 구현. 지연 후 성공 또는 실패한다.
    성공 결과는 build가 있으면 그 값(계약 모양), 없으면 {"fake": True}다."""

    def fake(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
        time.sleep(delay_seconds)
        if mode == "fail":
            raise PipelineError("가짜 파이프라인 실패")
        return build(ctx, payload) if build is not None else {"fake": True}

    return fake


def _fake_data_sync(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    """가짜 모드의 데이터 적재. 가짜 판(DuckDB 파일 없는 DataVersion)이 생기지 않게 늘 실패한다."""
    raise PipelineError(FAKE_DATA_SYNC_MESSAGE)


def build_fake_registry(mode: str, delay_seconds: float) -> PipelineRegistry:
    """모든 작업 종류에 가짜 구현을 붙인다. 로컬 개발·화면 연동용(PIPELINE_MODE=fake).
    데이터 적재만은 가짜 결과를 내지 않고 실패한다(backend가 없는 파일을 활성 판으로 쓰지 않게)."""
    registry = PipelineRegistry()
    for job_type in JobType:
        registry.register(job_type, make_fake_pipeline(mode, delay_seconds))
    # 검토·질문 생성·카드 구성·평가는 research가 근거 확인·저장·조회를 이어 볼 수 있게 계약 모양으로 돌려준다(#218, #219, #527, #289)
    registry.register(JobType.ANALYSIS, make_fake_pipeline(mode, delay_seconds, fake_analysis_result))
    registry.register(JobType.PREDICTION, make_fake_pipeline(mode, delay_seconds, fake_prediction_result))
    registry.register(JobType.CARD_PLAN, make_fake_pipeline(mode, delay_seconds, fake_card_plan_result))
    registry.register(JobType.EVALUATION, make_fake_pipeline(mode, delay_seconds, fake_evaluation_result))
    registry.register(JobType.SUMMARY, make_fake_pipeline(mode, delay_seconds, fake_summary_result))
    registry.register(JobType.ANALYST_VIEW, make_fake_pipeline(mode, delay_seconds, fake_analyst_view_result))
    registry.register(JobType.ANALYST_INSIGHT, make_fake_pipeline(mode, delay_seconds, fake_analyst_insight_result))
    registry.register(JobType.REPORT, make_fake_pipeline(mode, delay_seconds, fake_report_result))
    registry.register(JobType.DATA_SYNC, _fake_data_sync)
    return registry


def load_entrypoint(spec: str) -> Any:
    """"모듈경로:함수명" 문자열로 ai 담당 등록 함수를 불러온다. 형식이 틀리거나 없으면 기동을 멈춘다."""
    module_name, sep, attr = spec.partition(":")
    if not sep or not module_name or not attr:
        raise ValueError(f"PIPELINE_ENTRYPOINT 형식은 '모듈경로:함수명'이어야 합니다: {spec!r}")
    module = importlib.import_module(module_name)
    try:
        return getattr(module, attr)
    except AttributeError as e:
        raise ValueError(f"PIPELINE_ENTRYPOINT의 함수를 찾을 수 없습니다: {spec!r}") from e


def build_file_source(settings: "Settings") -> FileSource:
    """원본 파일 위치를 고른다. S3_BUCKET이 있으면 S3(자격증명은 기본 체인), 없으면 로컬 폴더."""
    if settings.s3_bucket:
        import boto3

        return S3FileSource(boto3.client("s3", region_name=settings.aws_region), settings.s3_bucket)
    return LocalFileSource(settings.file_storage_dir)


def build_real_registry(settings: "Settings", file_source: FileSource | None = None) -> PipelineRegistry:
    """ai 담당 등록 함수를 불러 실제 파이프라인을 붙인다(PIPELINE_MODE=real).

    - 등록 함수는 `register(registry)` 모양이고, 구현한 작업 종류만 register한다.
    - 자료 준비는 서버가 원본을 로컬로 준비해 payload의 `file_path`로 넘기도록 감싼다
      (ai 코드는 S3·로컬 구분 없이 경로만 읽는다). 결과는 확인한 뒤 같은 저장소의 `prepared/`에 남긴다(`prepared.py`, #431).
    - 등록된 검토·질문 생성은 반환 모양을 확인하도록 감싼다(`results.py`, ai-contract 2.15).
      가짜 모드의 `{"fake": true}`는 감싸지 않는다.
    - 등록되지 않은 작업 종류는 가짜로 채우지 않는다. 시작 요청을 501로 거절한다.
      TODO(#86 후속): 분석·예측 파이프라인(#66 등)이 생기면 ai 등록 함수에 추가되고, 그때 거절이 자연히 풀린다.
      배포에서 가짜 결과가 실제처럼 저장되는 일을 막으려고 섞어 쓰지 않는다.
    """
    registry = PipelineRegistry()
    if settings.pipeline_entrypoint:
        load_entrypoint(settings.pipeline_entrypoint)(registry)
    if registry.supports(JobType.DOCUMENT_PREPARATION):
        if file_source is None and not settings.s3_bucket and not settings.file_storage_dir:
            raise ValueError("자료 준비가 등록되면 S3_BUCKET 또는 FILE_STORAGE_DIR이 필요합니다.")
        source = file_source or build_file_source(settings)
        registry.register(
            JobType.DOCUMENT_PREPARATION,
            with_saved_result(with_staged_file(registry.get(JobType.DOCUMENT_PREPARATION), source), source),
        )
    for job_type in REQUIRED_FIELDS:
        if registry.supports(job_type):
            registry.register(job_type, with_result_check(registry.get(job_type), job_type))
    attach_data_sync(registry, settings)
    if not any(registry.supports(t) for t in JobType):
        logger.warning("실제 모드인데 등록된 작업이 없습니다. 모든 시작 요청이 501로 거절됩니다")
    return registry


def attach_data_sync(registry: PipelineRegistry, settings: "Settings") -> None:
    """작업 폴더(`DATASYNC_DATA_DIR`)가 있으면 실제 데이터 적재를 붙인다. `PIPELINE_MODE`와 상관없다(#215).

    가짜 적재는 의미가 없고(가짜 판을 만들지 않으려고 늘 실패), 작업 폴더를 준 것 자체가 실제로 적재하겠다는 뜻이다.
    그래서 운영은 자료 준비를 가짜로 둔 채(ai 함수가 붙기 전) 적재만 실제로 돌릴 수 있다.
    데이터 적재는 ai 등록 함수가 아니라 job-shell(backend 담당)이 붙인다. `S3_BUCKET`이 있으면 새 판을 S3에 올린다.
    """
    if not settings.datasync_data_dir:
        return
    upload = download = None
    if settings.s3_bucket:
        import boto3

        client = boto3.client("s3", region_name=settings.aws_region)
        upload = make_s3_uploader(client, settings.s3_bucket)
        download = make_s3_downloader(client, settings.s3_bucket)  # 건너뛰기에서 지난 판을 받는다(#487)
    registry.register(JobType.DATA_SYNC, make_data_sync_pipeline(settings.datasync_data_dir, upload=upload,
                                                                 duckdb_dir=settings.datasync_duckdb_dir,
                                                                 download=download))


def build_registry(settings: "Settings") -> PipelineRegistry:
    """설정(PIPELINE_MODE)에 따라 가짜 또는 실제 파이프라인 등록부를 만든다.
    데이터 적재는 두 모드 모두 작업 폴더가 있으면 실제로 붙는다(attach_data_sync)."""
    if settings.pipeline_mode == "real":
        return build_real_registry(settings)
    registry = build_fake_registry(settings.fake_pipeline_mode, settings.fake_pipeline_delay_seconds)
    attach_data_sync(registry, settings)
    return registry
