"""Kafka로 받은 작업 요청을 실행할 수 있는 모양(JobContext + payload)으로 바꾼다(#214, job-queue.md Q3·Q4).

요청 본문은 HTTP 시작 요청과 같다(research 아웃박스가 `AnalysisRequest` 등을 그대로 싣는다). 그래서 HTTP 라우터와
같은 요청 모델로 검증하고, 기준 시점·허용 문서·판을 같은 규칙으로 JobContext에 고정한다. 자료 준비(#861)처럼
기준 시점·허용 문서가 없는 요청은 HTTP 시작과 같이 둘 다 None으로 둔다. 다른 점은 작업 번호다.
HTTP는 job-shell이 번호를 만들지만, Kafka는 메시지 키인 research 작업 번호를 그대로 쓴다(상태 원본이 research라서).
"""

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from pydantic import BaseModel, ValidationError

from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import JobContext
from job_shell.jobs.router import (
    AnalysisJobRequest,
    CardPlanJobRequest,
    DocumentPreparationJobRequest,
    PredictionJobRequest,
    _payload,
    _scope,
)
from job_shell.kafka.envelope import Envelope
from job_shell.kafka.topics import REQUEST_EVENT_TYPE, REQUEST_EVENT_VERSION

# 작업 종류별 요청 모델. KAFKA_REQUEST_TOPICS와 같은 종류다
REQUEST_MODELS: dict[JobType, type[BaseModel]] = {
    JobType.DOCUMENT_PREPARATION: DocumentPreparationJobRequest,
    JobType.CARD_PLAN: CardPlanJobRequest,
    JobType.ANALYSIS: AnalysisJobRequest,
    JobType.PREDICTION: PredictionJobRequest,
}


class InvalidRequestError(ValueError):
    """읽을 수 없는 요청(모양이 틀림·모르는 버전). 다시 받아도 같으므로 다시 시도하지 않는다(job-queue.md Q7)."""


@dataclass(frozen=True)
class ParsedRequest:
    context: JobContext
    payload: dict[str, Any]


def research_job_id(key: bytes | None) -> int:
    """메시지 키(research 작업 번호)를 읽는다.

    Raises:
        InvalidRequestError: 키가 없거나 1 이상의 정수가 아닐 때
    """
    try:
        job_id = int(key.decode("ascii")) if key else 0
    except (UnicodeDecodeError, ValueError) as e:
        raise InvalidRequestError("키가 작업 번호가 아님") from e
    if job_id < 1:
        raise InvalidRequestError("키가 작업 번호가 아님")
    return job_id


def parse(job_type: JobType, job_id: int, envelope: Envelope) -> ParsedRequest:
    """봉투의 요청을 검증해 JobContext와 payload로 바꾼다.

    Raises:
        InvalidRequestError: 요청 이벤트가 아니거나, 모르는 버전이거나, 요청 모델 검증에 실패했을 때
    """
    if envelope.event_type != REQUEST_EVENT_TYPE or envelope.event_version != REQUEST_EVENT_VERSION:
        raise InvalidRequestError(f"모르는 이벤트: {envelope.event_type} v{envelope.event_version}")
    try:
        body = REQUEST_MODELS[job_type].model_validate(envelope.payload)
    except ValidationError as e:
        # 검증 오류에는 요청 내용이 섞일 수 있어 위치만 남긴다
        locations = ", ".join(".".join(str(p) for p in err["loc"]) for err in e.errors())
        raise InvalidRequestError(f"요청 모양이 다름: {locations}") from e
    return ParsedRequest(context=_context(job_id, body), payload=_payload(body))


def _context(job_id: int, body: BaseModel) -> JobContext:
    """검증한 요청으로 JobContext를 만든다. HTTP 시작(`JobService.create_job`)과 같은 값을 고정한다.

    허용 문서 목록이 없는 요청(자료 준비)은 기준 시점·허용 문서·판을 모두 비운다. 허용 목록 None은
    "이 작업 종류에 허용 목록이 없다"는 뜻이다(전체 허용이 아니다, `JobContext`).
    """
    if not hasattr(body, "allowed_documents"):
        return JobContext(job_id=str(job_id), as_of_date=None, allowed_document_version_ids=None)
    scope = _scope(body.data_version, body.allowed_documents)
    return JobContext(
        job_id=str(job_id),
        as_of_date=body.as_of_date,
        allowed_document_version_ids=frozenset(d.document_version_id for d in body.allowed_documents),
        data_version=scope["data_version"],
        allowed_document_keys=MappingProxyType(dict(scope["allowed_document_keys"])),
    )
