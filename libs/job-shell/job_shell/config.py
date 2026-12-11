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
    # 카드 구성(CARD_PLAN) 전용 실행 자리(#579). 공용 자리(max_concurrent_jobs)와 따로 세어, 분석·질문 생성이 공용 자리를
    # 모두 차지해도 사용자가 기다리는 카드 구성은 바로 시작한다. 0이면 전용 자리 없이 공용 자리를 같이 쓴다(이전 동작).
    # 카드 구성은 LLM·retrieval 호출을 기다리는 짧은 작업이라 자리를 더해도 CPU·메모리 부담이 작다
    card_plan_concurrent_jobs: int = Field(default=2, ge=0)
    # 정리(SUMMARY, #630) 전용 실행 자리. 카드 구성과 같은 이유(사용자가 화면에서 기다리는 짧은 LLM 작업)로 따로 센다.
    # 0이면 공용 자리를 같이 쓴다
    summary_concurrent_jobs: int = Field(default=2, ge=0)
    # 애널리스트 의견(ANALYST_VIEW, #657) 전용 실행 자리. 정리와 같은 이유(사용자가 화면에서 기다리는 작업)로 따로 센다.
    # 0이면 공용 자리를 같이 쓴다
    analyst_view_concurrent_jobs: int = Field(default=2, ge=0)
    # 둘러보기 연간 애널리스트 Agent(ANALYST_INSIGHT, #669) 전용 실행 자리. 적재 뒤 배치로 3사 × 연도가 한꺼번에 오므로
    # 화면에서 기다리는 캔버스 작업과 자리를 나눈다. 0이면 공용 자리를 같이 쓴다
    analyst_insight_concurrent_jobs: int = Field(default=1, ge=0)
    # 보고서 생성(REPORT, #830) 전용 실행 자리. 요약과 같은 이유(사용자가 화면에서 기다리는 LLM 작업)로 따로 센다.
    # 0이면 공용 자리를 같이 쓴다
    report_concurrent_jobs: int = Field(default=2, ge=0)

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
    # DuckDB 판을 만드는 폴더. 없으면 <datasync_data_dir>/duckdb. 작업 폴더가 EFS처럼 무작위 쓰기가 느린 저장소일 때
    # 판(임시 파일·WAL 포함)만 빠른 로컬 디스크에서 만들려고 둔다. 원본·문서는 datasync_data_dir에 그대로 남는다
    datasync_duckdb_dir: str | None = None

    # 실제 파이프라인이 붙기 전까지 쓰는 가짜 구현의 동작
    fake_pipeline_mode: Literal["success", "fail"] = "success"
    fake_pipeline_delay_seconds: float = Field(default=3.0, ge=0)
    # 분석·질문 생성 실행 시간 상한(초). 넘기면 FAILED로 끝내고 늦게 온 결과는 버린다(worker.py).
    # TODO(#332): 10분은 임시 값이다. ai팀 실행 시간 측정 결과가 나오면 기본값을 다시 정한다
    analysis_timeout_seconds: float = Field(default=600.0, gt=0)
    prediction_timeout_seconds: float = Field(default=600.0, gt=0)
    # 프롬프트 카드 구성(#527)은 후보를 찾아 고르는 일이라 분석보다 짧게 둔다. 임시 값이고 운영 측정 뒤 정한다
    card_plan_timeout_seconds: float = Field(default=300.0, gt=0)
    # 예측 평가(#289)는 리포트 목록·PDF를 읽고 LLM을 한 번(형식이 틀리면 두 번) 부른다. 질문 생성과 같게 두고 운영 측정 뒤 정한다
    evaluation_timeout_seconds: float = Field(default=600.0, gt=0)
    # 정리(#630)는 고른 카드만 펼치고 LLM을 많아야 두 번 부른다(agent-summary.md 7.1). 카드 구성과 같게 두고 운영 측정 뒤 정한다
    summary_timeout_seconds: float = Field(default=300.0, gt=0)
    # 애널리스트 의견(#657)은 예측모델 한 번과 요약 LLM을 부른다. 정리와 같게 두고 운영 측정 뒤 정한다(ai-contract 2.19)
    analyst_view_timeout_seconds: float = Field(default=300.0, gt=0)
    # 둘러보기 연간 애널리스트 Agent(#669). 캔버스와 같은 일을 하므로 같게 두고 운영 측정 뒤 정한다(ai-contract 2.20)
    analyst_insight_timeout_seconds: float = Field(default=300.0, gt=0)
    # 보고서 생성(#830)은 도구 호출 반복(200초 상한)과 Jupeter를 부른다. 요약과 같게 두고 운영 측정 뒤 정한다(ai-contract 2.21)
    report_timeout_seconds: float = Field(default=300.0, gt=0)
    # 데이터 적재(#874). 평소 1시간 30분~2시간, 첫 배치는 30~40분 더 걸려(datasync.md S21·S22) 평소 최대의 두 배로 둔다.
    # 넘기면 FAILED로 끝내 research가 멈춘 적재를 진행 중으로 붙잡지 않게 한다. 스레드는 끝날 때까지 자리·적재 잠금(S13)을 쥔다.
    # TODO(#874): ai팀 실제 적재 시간 측정을 보고 다시 정한다
    data_sync_timeout_seconds: float = Field(default=14400.0, gt=0)
    # 종료 시 실행 중인 작업을 기다리는 최대 시간. 넘기면 FAILED로 기록한다
    shutdown_timeout_seconds: float = Field(default=20.0, ge=0)
    # 저장소 호출 실패 시 즉시 재시도 횟수(첫 시도 포함)와 첫 대기 시간(지수 증가)
    store_retry_attempts: int = Field(default=3, ge=1)
    store_retry_delay_seconds: float = Field(default=0.5, ge=0)
    # 최종 상태 저장에 끝내 실패한 작업을 다시 저장해 보는 주기
    pending_retry_interval_seconds: float = Field(default=5.0, gt=0)
    log_level: str = "INFO"

    # Kafka 작업 대기열(#214, docs/backend/job-queue.md Q4·Q5). KAFKA_JOB_TYPES가 비어 있으면 소비자를 띄우지 않는다
    # (지금과 같이 HTTP로만 받는다). research의 전송 방식(app.job.transport)과 같은 종류를 켠다.
    kafka_bootstrap_servers: str | None = None
    # Kafka로 받을 작업 종류. 쉼표로 여러 개(예: "card-plan,analysis"). 받을 수 있는 종류는 KAFKA_REQUEST_TOPICS
    kafka_job_types: str = ""
    # 파드 이름(StatefulSet: agent-0 등). 소비자 고정 ID(group.instance.id)에 쓴다. 없으면 고정 ID 없이 붙는다
    pod_name: str | None = None
    # 소비자가 응답하지 않을 때 그룹에서 빼기까지 기다리는 시간. 고정 ID로 재배포 때 리밸런스를 피하려면 파드 재시작
    # 시간보다 길어야 한다(브로커 상한 30분). TODO(#214 10장): 파드 재시작 시간을 재 보고 정한다
    kafka_session_timeout_ms: int = Field(default=45_000, ge=6_000, le=1_800_000)
    # 파티션을 넘겨주기 전에 그 파티션의 실행 중 작업이 끝나기를 기다리는 상한(초). 카드 구성 상한(5분)보다 길게 둔다
    kafka_rebalance_wait_seconds: float = Field(default=330.0, gt=0)

    @model_validator(mode="after")
    def _check_pipeline_settings(self) -> "Settings":
        """잘못된 조합을 기동 시점에 막는다. 빈 문자열은 값이 없는 것으로 본다."""
        self.pipeline_entrypoint = self.pipeline_entrypoint or None
        self.s3_bucket = self.s3_bucket or None
        self.aws_region = self.aws_region or None
        self.file_storage_dir = self.file_storage_dir or None
        self.datasync_data_dir = self.datasync_data_dir or None
        self.datasync_duckdb_dir = self.datasync_duckdb_dir or None
        self.kafka_bootstrap_servers = self.kafka_bootstrap_servers or None
        self.pod_name = self.pod_name or None
        if self.s3_bucket is not None and self.aws_region is None:
            raise ValueError("S3_BUCKET이 설정됐지만 AWS_REGION이 비어 있습니다.")
        # 자료 준비 원본 위치(S3_BUCKET 또는 FILE_STORAGE_DIR)는 자료 준비가 등록될 때 확인한다(jobs.registry)
        if self.kafka_job_type_list:
            if self.kafka_bootstrap_servers is None:
                raise ValueError("KAFKA_JOB_TYPES가 설정됐지만 KAFKA_BOOTSTRAP_SERVERS가 비어 있습니다.")
            # 결과 본문은 파일 저장소에 쓰고 상태 이벤트에는 위치만 싣는다(job-queue.md Q5)
            if self.s3_bucket is None and self.file_storage_dir is None:
                raise ValueError("KAFKA_JOB_TYPES가 설정됐지만 결과를 쓸 S3_BUCKET·FILE_STORAGE_DIR가 모두 비어 있습니다.")
        return self

    @property
    def kafka_job_type_list(self) -> list[JobType]:
        """KAFKA_JOB_TYPES를 작업 종류 목록으로 읽는다(중복 제거, 순서 유지).

        Raises:
            ValueError: 모르는 종류이거나 아직 Kafka로 받을 수 없는 종류일 때
        """
        from job_shell.kafka.topics import KAFKA_REQUEST_TOPICS

        types: list[JobType] = []
        for raw in self.kafka_job_types.split(","):
            name = raw.strip()
            if not name:
                continue
            try:
                job_type = JobType(name)
            except ValueError as e:
                raise ValueError(f"KAFKA_JOB_TYPES에 모르는 작업 종류가 있습니다: {name}") from e
            if job_type not in KAFKA_REQUEST_TOPICS:
                raise ValueError(f"{name}은 아직 Kafka로 받을 수 없습니다. 받을 수 있는 종류: "
                                 + ", ".join(t.value for t in KAFKA_REQUEST_TOPICS))
            if job_type not in types:
                types.append(job_type)
        return types
