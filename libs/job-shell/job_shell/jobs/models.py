from dataclasses import dataclass
from enum import StrEnum


class JobStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class JobType(StrEnum):
    DOCUMENT_PREPARATION = "document-preparation"
    ANALYSIS = "analysis"
    PREDICTION = "prediction"
    # 프롬프트 카드 구성(#527, docs/backend/card-plan.md). 문장으로 캔버스 카드·연결 배치안을 만든다
    CARD_PLAN = "card-plan"
    DATA_SYNC = "data-sync"


@dataclass(frozen=True)
class Job:
    job_id: str
    job_type: JobType
    status: JobStatus
    result_json: str | None
    error_message: str | None
    created_at: str
    started_at: str | None
    finished_at: str | None
