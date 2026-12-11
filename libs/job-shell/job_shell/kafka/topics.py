"""작업 대기열 토픽 이름(#214, docs/backend/job-queue.md Q2). research `JobTransports.REQUEST_TOPICS`와 같아야 한다.

토픽은 앱이 만들지 않는다(infra `kafka-topics.yaml`, kafka.md K8).
"""

from job_shell.jobs.models import JobType

# Kafka로 받을 수 있는 작업 종류와 요청 토픽. research가 Kafka로 보낼 수 있는 종류와 같다(카드 구성·분석·질문 생성).
# 자료 준비·데이터 적재·평가는 시작 방식이 달라 뒤 단계에서 옮긴다(job-queue.md 4장)
KAFKA_REQUEST_TOPICS: dict[JobType, str] = {
    # 자료 준비(#861). ingestion-worker가 받는다
    JobType.DOCUMENT_PREPARATION: "telescope.job.document-preparation-requested",
    JobType.CARD_PLAN: "telescope.job.card-plan-requested",
    JobType.ANALYSIS: "telescope.job.analysis-requested",
    JobType.PREDICTION: "telescope.job.prediction-requested",
}

# job-shell → research 상태 이벤트(job-queue.md Q5)
STATUS_TOPIC = "telescope.job.status"

# 읽을 수 없는 요청을 옮기는 DLQ(job-queue.md Q2·Q7). 요청 토픽마다 두지 않고 하나로 모으고 원래 토픽을 헤더에 남긴다
DLQ_TOPIC = "telescope.job.requested-dlq"
DLQ_HEADER_ORIGINAL_TOPIC = "original-topic"
DLQ_HEADER_REASON = "reason"

# research가 독 메시지로 끝낸 작업을 알리는 취소 토픽(압축, job-queue.md Q7). research JobTransports.CANCEL_TOPIC과 같다.
# 모든 파드가 처음부터 읽어 취소된 작업 번호를 들고, 그 작업 요청은 실행하지 않고 DLQ로 남긴다.
CANCEL_TOPIC = "telescope.job.cancelled"

# 요청 봉투의 eventType·eventVersion(research JobOutboxRelay.EVENT_TYPE·EVENT_VERSION)
REQUEST_EVENT_TYPE = "job.requested"
REQUEST_EVENT_VERSION = 1
# 상태 봉투의 eventType·eventVersion
STATUS_EVENT_TYPE = "job.status"
STATUS_EVENT_VERSION = 1


def consumer_group(job_type: JobType) -> str:
    """작업 종류별 소비자 그룹(job-queue.md Q4). 같은 그룹의 파드들이 파티션을 나눠 갖는다."""
    return f"job-shell-{job_type.value}"
