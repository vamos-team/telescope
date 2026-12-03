import re
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from job_shell.jobs.models import JobType


class Settings(BaseSettings):
    # 같은 .env에 ai 파이프라인 코드가 직접 읽는 키(OPENAI_API_KEY, PARSER_EMBED_MODEL, HF_TOKEN 등)가 함께 있을 수 있다.
    # 서버가 선언하지 않은 키는 무시한다(기본값 forbid면 값이 채워지는 순간 기동이 실패한다).
    # 선언한 필드의 검증은 그대로다. 대신 서버 키의 오타도 조용히 무시되므로 이름은 .env.example을 따른다.
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # backend가 X-Internal-Api-Key 헤더로 보내는 공유 비밀키
    internal_api_key: str = Field(min_length=1)
    # 작업 상태 SQLite 파일 경로. git에 올라가지 않도록 data/ 아래를 가리킨다
    db_path: str = Field(min_length=1)
    # 동시에 실행하는 파이프라인 수(워커 수).
    # TODO(#86 후속): 실제 자료 준비 파이프라인(Docling·임베딩 모델 동시 로드)이 붙으면 메모리 기준으로 기본값을 다시 정한다
    max_concurrent_jobs: int = Field(default=2, ge=1)

    # fake: 모든 작업 종류에 가짜 구현. real: ai 등록 함수(pipeline_entrypoint)가 붙인 작업만 받고 나머지는 501.
    # 데이터 적재는 두 모드 모두 datasync_data_dir가 있으면 실제로 돈다(없으면 fake는 실패, real은 501)
    pipeline_mode: Literal["fake", "real"] = "fake"
    # real 모드에서 불러올 ai 담당 등록 함수. "모듈경로:함수명" (예: "ai.pipelines:register").
    # 함수는 register(registry: PipelineRegistry) -> None 모양이다
    pipeline_entrypoint: str | None = None

    # 자료 준비 원본 위치. S3_BUCKET이 있으면 S3(배포), 없으면 file_storage_dir(로컬).
    # file_storage_dir는 backend의 FILE_STORAGE_DIR과 같은 폴더를 가리켜야 한다. 실행 위치마다 상대 경로가 달라
    # 기본값을 두지 않는다
    s3_bucket: str | None = None
    aws_region: str | None = None
    file_storage_dir: str | None = None

    # 재무 데이터 적재(#135) 작업 폴더. 원본은 <dir>/raw, DuckDB 판 파일은 <dir>/duckdb/finance-<실행번호>.duckdb.
    # 값이 있으면 PIPELINE_MODE와 상관없이 실제로 적재한다(#215). S3_BUCKET이 있으면 새 판을 S3 duckdb/에 올리고
    # 파드 안 판 파일은 지운다. DART API 키는 수집기가 OPENDART_API_KEY로 직접 읽는다
    datasync_data_dir: str | None = None

    # 실제 파이프라인이 붙기 전까지 쓰는 가짜 구현의 동작
    fake_pipeline_mode: Literal["success", "fail"] = "success"
    fake_pipeline_delay_seconds: float = Field(default=3.0, ge=0)
    # 분석·질문 생성 실행 시간 상한(초). 넘기면 FAILED로 끝내고 늦게 온 결과는 버린다(worker.py).
    # TODO(#332): 10분은 임시 값이다. ai팀 실행 시간 측정 결과가 나오면 기본값을 다시 정한다
    analysis_timeout_seconds: float = Field(default=600.0, gt=0)
    prediction_timeout_seconds: float = Field(default=600.0, gt=0)
    # 종료 시 실행 중인 작업을 기다리는 최대 시간. 넘기면 FAILED로 기록한다
    shutdown_timeout_seconds: float = Field(default=20.0, ge=0)
    # 저장소 호출 실패 시 즉시 재시도 횟수(첫 시도 포함)와 첫 대기 시간(지수 증가)
    store_retry_attempts: int = Field(default=3, ge=1)
    store_retry_delay_seconds: float = Field(default=0.5, ge=0)
    # 최종 상태 저장에 끝내 실패한 작업을 다시 저장해 보는 주기
    pending_retry_interval_seconds: float = Field(default=5.0, gt=0)
    log_level: str = "INFO"

    # 작업 대기열(#214, docs/backend/job-queue.md). kafka_job_types에 적은 작업 종류만 Kafka에서도 받는다. 비어 있으면 쓰지 않는다.
    # 쉼표로 잇는다(예: "prediction,analysis"). 한 종류는 한 서비스(agent 또는 ingestion-worker)에만 적는다
    kafka_bootstrap_servers: str = ""
    kafka_job_types: str = ""
    # 이 서비스의 파드 수와 이 파드의 번호. 번호를 주지 않으면 StatefulSet 파드 이름(agent-0)의 끝 숫자를 쓴다
    kafka_worker_count: int = Field(default=1, ge=1)
    kafka_worker_index: int | None = Field(default=None, ge=0)
    hostname: str = ""

    @model_validator(mode="after")
    def _check_pipeline_settings(self) -> "Settings":
        """잘못된 조합을 기동 시점에 막는다. 빈 문자열은 값이 없는 것으로 본다."""
        self.pipeline_entrypoint = self.pipeline_entrypoint or None
        self.s3_bucket = self.s3_bucket or None
        self.aws_region = self.aws_region or None
        self.file_storage_dir = self.file_storage_dir or None
        self.datasync_data_dir = self.datasync_data_dir or None
        if self.s3_bucket is not None and self.aws_region is None:
            raise ValueError("S3_BUCKET이 설정됐지만 AWS_REGION이 비어 있습니다.")
        if self.kafka_enabled_types:
            if not self.kafka_bootstrap_servers.strip():
                raise ValueError("KAFKA_JOB_TYPES가 설정됐지만 KAFKA_BOOTSTRAP_SERVERS가 비어 있습니다.")
            if self.kafka_partition_owner >= self.kafka_worker_count:
                raise ValueError("파드 번호는 KAFKA_WORKER_COUNT보다 작아야 합니다.")
        # 자료 준비 원본 위치(S3_BUCKET 또는 FILE_STORAGE_DIR)는 자료 준비가 등록될 때 확인한다(jobs.registry)
        return self

    @property
    def kafka_enabled_types(self) -> list[JobType]:
        """Kafka에서 받을 작업 종류. 모르는 이름이 있으면 ValueError."""
        return [JobType(name.strip()) for name in self.kafka_job_types.split(",") if name.strip()]

    @property
    def kafka_partition_owner(self) -> int:
        """이 파드의 번호. 파드가 하나면 0이고, 여럿인데 번호를 알 수 없으면 ValueError."""
        if self.kafka_worker_index is not None:
            return self.kafka_worker_index
        if self.kafka_worker_count == 1:
            return 0
        match = re.search(r"-(\d+)$", self.hostname)
        if match is None:
            raise ValueError("파드가 여럿이면 KAFKA_WORKER_INDEX나 StatefulSet 파드 이름이 필요합니다.")
        return int(match.group(1))
