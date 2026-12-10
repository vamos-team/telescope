from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # backend·ai 서비스가 X-Internal-Api-Key 헤더로 보내는 공유 비밀키
    internal_api_key: str = Field(min_length=1)

    # 조회 대상. DuckDB 판은 S3에서 받아 읽기 전용으로 연다(데이터 파이프라인이 S3에 올린다).
    s3_bucket: str | None = None
    aws_region: str | None = None
    # 문서 검색용 Chroma 주소(예: http://chroma:8000)
    chroma_url: str | None = None
    # 로컬 개발·테스트 전용: 설정하면 Chroma 서버 대신 이 폴더의 Chroma를 연다.
    chroma_local_path: str | None = None
    # 올린 자료의 준비 결과(prepared/{documentVersionId}.json). 원본과 같은 파일 저장소 버킷이고,
    # 로컬은 backend와 같은 FILE_STORAGE_DIR 아래 prepared/를 읽는다.
    file_storage_s3_bucket: str | None = None
    file_storage_dir: str | None = None

    # DuckDB 판. 어느 판을 열지는 부르는 쪽이 요청마다 dataVersion{id, duckdbPath}로 알려 준다(ai-contract 2.14).
    # duckdbPath는 S3 키이고, 이 접두어 안의 키만 연다(datasync.md: duckdb/finance-<실행번호>.duckdb).
    duckdb_s3_prefix: str = "duckdb/"
    # S3에서 받은 판을 두는 Pod 로컬 폴더와, 열어 둘 판 개수 상한(넘치면 오래 안 쓴 판부터 닫고 지운다)
    duckdb_cache_dir: str = "/tmp/retrieval-duckdb"
    duckdb_cache_max_versions: int = Field(default=3, ge=1)
    # 판(DuckDB 인스턴스)마다 쓰는 메모리·스레드 상한. 지정하지 않으면 DuckDB가 노드 메모리 기준으로 잡아
    # Pod 상한(infra/k8s/retrieval.yaml)을 넘겨 OOMKilled가 난다(#370). 판이 여러 개 열리면 판마다 따로 든다.
    duckdb_memory_limit: str = "256MB"
    duckdb_threads: int = Field(default=2, ge=1)
    # 판마다 동시에 실행하는 조회 수. 넘치면 앞의 조회가 끝날 때까지 기다린다. 여러 조회가 겹치면 위 메모리 상한을 넘겨 실패하고,
    # CPU 0.5코어에서는 한 번에 하나씩이 가장 빨랐다(#426)
    duckdb_max_queries: int = Field(default=1, ge=1)
    # 조회가 자리를 기다리는 최대 시간(초). 넘기면 503으로 거절한다. 끝없이 기다리면 스레드가 모두 찬다(#426)
    duckdb_max_wait_seconds: float = Field(default=10.0, gt=0)
    # 로컬 개발·테스트 전용: 설정하면 S3 대신 이 폴더 안의 파일을 duckdbPath(상대 경로)로 연다.
    duckdb_local_root: str | None = None

    # ingestion-worker 내부 경로 주소(예: http://ingestion-worker:8000). 네이버 뉴스 실시간 검색(search_news_live, #756)에 쓴다.
    # research의 INGEST_SERVICE_BASE_URL과 같은 값이다. 키는 INTERNAL_API_KEY를 그대로 보낸다(같은 비밀값).
    # 비우면 search_news_live는 NEWS_LIVE_UNAVAILABLE 오류다.
    ingest_service_base_url: str | None = None
    ingest_timeout_seconds: float = Field(default=15.0, gt=0)

    model_server_url: str = "http://model-server:8000"
    model_server_timeout_seconds: float = Field(default=30.0, gt=0)

    # /mcp 동시 처리 상한. 도구는 화면용 입구와 같은 스레드 풀에서 돌므로 agent가 몰려도 화면 몫을 남긴다
    mcp_max_concurrency: int = Field(default=8, ge=1)

    @model_validator(mode="after")
    def check(self) -> "Settings":
        if (self.s3_bucket or self.file_storage_s3_bucket) and not self.aws_region:
            raise ValueError("S3 버킷이 설정됐지만 AWS_REGION이 비어 있습니다.")
        if not self.duckdb_s3_prefix.endswith("/") or self.duckdb_s3_prefix.startswith("/"):
            raise ValueError("DUCKDB_S3_PREFIX는 'duckdb/'처럼 /로 끝나고 /로 시작하지 않아야 합니다.")
        return self
