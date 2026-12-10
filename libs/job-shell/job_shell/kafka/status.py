"""상태 이벤트 발행과 결과 저장(#214, docs/backend/job-queue.md Q5·Q7).

상태 이벤트(`telescope.job.status`, 키 = research 작업 번호)의 payload:

    { jobId, attemptId, status, startedAt?, finishedAt?, errorMessage?, resultLocation? }

- attemptId: 요청을 받아 실행을 시작할 때마다 새로 만든다. 같은 실행의 RUNNING과 최종 상태는 같은 번호다. research는 현재
  실행 번호의 최종 상태만 반영한다(리밸런스로 두 파드에서 같은 작업이 겹쳐도 예전 실행이 새 결과를 덮지 않게).
- resultLocation: 성공 결과는 본문을 싣지 않고 파일 저장소(S3·로컬)에 쓴 뒤 그 키만 싣는다. 브로커 메시지 상한(약 1MB)을
  신경 쓰지 않게 하려는 것이다. 키는 `job-results/{jobId}/{attemptId}.json`이다.
- 값이 없는 칸은 싣지 않는다.

발행·저장이 실패하면 간격을 늘려 다시 시도한다. 브로커가 돌아올 때까지 기다리며, 그동안 받은 쪽은 커밋하지 않는다.
종료할 때(abort)만 멈추고, 커밋하지 않은 요청은 다른 파드가 다시 받는다.
"""

import logging
import threading
import time
import uuid
from collections.abc import Callable
from typing import Any, Protocol, TypeVar

from job_shell.jobs.files import FileSource
from job_shell.kafka import envelope
from job_shell.kafka.topics import (DLQ_HEADER_ORIGINAL_TOPIC, DLQ_HEADER_REASON, DLQ_TOPIC, STATUS_EVENT_TYPE,
                                     STATUS_EVENT_VERSION, STATUS_TOPIC)

logger = logging.getLogger(__name__)

RESULT_PREFIX = "job-results"
# 한 번 발행에서 브로커 확인을 기다리는 시간(초). 넘기면 실패로 보고 다시 시도한다
DELIVERY_TIMEOUT_SECONDS = 10.0
RETRY_INITIAL_SECONDS = 0.5
RETRY_MAX_SECONDS = 30.0

T = TypeVar("T")


class ProducerLike(Protocol):
    """confluent_kafka.Producer 중 쓰는 부분. 시험에서는 가짜로 바꾼다."""

    def produce(self, topic: str, value: bytes, key: str, headers: list[tuple[str, str]],
                on_delivery: Callable[[Any, Any], None]) -> None: ...

    def poll(self, timeout: float) -> int: ...

    def flush(self, timeout: float) -> int: ...


class PublishError(Exception):
    """브로커가 받았다고 확인하지 않았다. 지나갈 수 있는 실패라 다시 시도한다."""


class Aborted(Exception):
    """종료 중이라 다시 시도를 멈췄다. 커밋하지 않은 요청은 다른 파드가 다시 받는다."""


class StatusPublisher:
    """상태 이벤트를 보내고 브로커 확인(acks=all)까지 기다린다. 프로듀서는 스레드 안전해 여러 작업이 함께 쓴다."""

    def __init__(self, producer: ProducerLike, delivery_timeout: float = DELIVERY_TIMEOUT_SECONDS) -> None:
        """delivery_timeout은 한 번 발행에서 브로커 확인을 기다리는 시간이다."""
        self._producer = producer
        self._delivery_timeout = delivery_timeout

    def publish(self, job_id: int, payload: dict[str, Any], trace_id: str | None) -> None:
        """한 번 보낸다.

        Raises:
            PublishError: 시간 안에 확인을 받지 못했거나 브로커가 거절했을 때
        """
        value = envelope.write(STATUS_EVENT_TYPE, STATUS_EVENT_VERSION, payload, trace_id)
        delivered = threading.Event()
        failure: list[Any] = []

        def on_delivery(error: Any, _message: Any) -> None:
            if error is not None:
                failure.append(error)
            delivered.set()

        try:
            self._producer.produce(STATUS_TOPIC, value=value, key=str(job_id),
                                   headers=[(envelope.TRACE_HEADER, envelope.trace_id_of(value))],
                                   on_delivery=on_delivery)
        except Exception as e:  # 큐 가득 참(BufferError) 등
            raise PublishError(type(e).__name__) from e
        deadline = time.monotonic() + self._delivery_timeout
        while not delivered.is_set():
            if time.monotonic() > deadline:
                raise PublishError("브로커 확인 시간 초과")
            self._producer.poll(0.1)
        if failure:
            raise PublishError(str(failure[0]))

    def close(self, timeout: float = 5.0) -> None:
        """보내지 않은 메시지를 내보내고 닫는다."""
        left = self._producer.flush(timeout)
        if left:
            logger.warning("종료할 때 보내지 못한 상태 이벤트 %d건", left)


class DlqPublisher:
    """읽을 수 없는 요청을 DLQ 토픽({@code telescope.job.requested-dlq})으로 옮긴다(job-queue.md Q7).

    원래 메시지를 그대로 싣고, 원래 토픽과 사유를 헤더에 남겨 운영자가 한 곳에서 본다. 상태 발행기와 같은 프로듀서를
    함께 쓴다(닫기는 상태 발행기가 맡는다). 브로커가 거절하면 PublishError를 올려 부르는 쪽이 다시 시도하게 한다.
    """

    def __init__(self, producer: ProducerLike, delivery_timeout: float = DELIVERY_TIMEOUT_SECONDS) -> None:
        self._producer = producer
        self._delivery_timeout = delivery_timeout

    def publish(self, original_topic: str, key: Any, value: Any, reason: str) -> None:
        """원래 메시지를 DLQ로 보낸다.

        Raises:
            PublishError: 시간 안에 확인을 받지 못했거나 브로커가 거절했을 때
        """
        delivered = threading.Event()
        failure: list[Any] = []

        def on_delivery(error: Any, _message: Any) -> None:
            if error is not None:
                failure.append(error)
            delivered.set()

        headers = [(DLQ_HEADER_ORIGINAL_TOPIC, original_topic), (DLQ_HEADER_REASON, (reason or "")[:500])]
        try:
            self._producer.produce(DLQ_TOPIC, value=value, key=key, headers=headers, on_delivery=on_delivery)
        except Exception as e:
            raise PublishError(type(e).__name__) from e
        deadline = time.monotonic() + self._delivery_timeout
        while not delivered.is_set():
            if time.monotonic() > deadline:
                raise PublishError("브로커 확인 시간 초과")
            self._producer.poll(0.1)
        if failure:
            raise PublishError(str(failure[0]))


class ResultStore:
    """성공 결과 본문을 파일 저장소에 쓰고 키를 돌려준다(자료 준비 결과와 같은 저장소)."""

    def __init__(self, source: FileSource) -> None:
        """자료 준비 결과와 같은 저장소(S3·로컬)를 쓴다."""
        self._source = source

    def save(self, job_id: int, attempt_id: str, result_json: str) -> str:
        """결과를 쓴다. 같은 실행 번호로 다시 쓰면 같은 키를 덮는다(같은 결과라 문제없다).

        Raises:
            PipelineError: 저장소에 쓰지 못했을 때(지나갈 수 있는 실패라 부르는 쪽이 다시 시도한다)
        """
        key = f"{RESULT_PREFIX}/{job_id}/{attempt_id}.json"
        self._source.save(key, result_json.encode("utf-8"))
        return key


def retry_until(fn: Callable[[], T], abort: threading.Event, what: str, job_id: int,
                initial: float = RETRY_INITIAL_SECONDS, maximum: float = RETRY_MAX_SECONDS) -> T:
    """성공하거나 종료할 때까지 간격을 늘려 다시 시도한다(job-queue.md Q7 "상태 발행 실패").

    Raises:
        Aborted: 종료가 시작됐을 때
    """
    delay = initial
    while True:
        if abort.is_set():
            raise Aborted(what)
        try:
            return fn()
        except Exception as e:
            logger.warning("%s 실패, %.1f초 뒤 다시 시도: job_id=%s reason=%s", what, delay, job_id, type(e).__name__)
        if abort.wait(delay):
            raise Aborted(what)
        delay = min(delay * 2, maximum)


class KafkaStatusSink:
    """Kafka로 받은 작업 하나의 상태를 상태 토픽에 남긴다(워커의 StatusSink). 실행 한 번마다 하나 만든다.

    최종 상태(성공·실패)를 브로커가 확인하면 on_done을 부른다. 받은 쪽은 그때 오프셋을 커밋한다(처리 뒤 커밋, Q4).
    """

    def __init__(self, job_id: int, trace_id: str | None, publisher: StatusPublisher, results: ResultStore,
                 on_done: Callable[[], None], abort: threading.Event) -> None:
        """on_done은 최종 상태가 브로커에 남은 뒤 한 번 부른다. abort가 서면 다시 시도를 멈춘다."""
        self.job_id = job_id
        self.attempt_id = str(uuid.uuid4())
        self._trace_id = trace_id
        self._publisher = publisher
        self._results = results
        self._on_done = on_done
        self._abort = abort
        self._started_at: str | None = None
        self._done = False

    def mark_running(self, job_id: str) -> bool:
        """RUNNING을 보낸다. research는 서로 다른 실행 번호의 RUNNING 수로 시도 횟수를 센다(Q7)."""
        self._started_at = envelope.utc_now()
        self._send({"status": "RUNNING", "startedAt": self._started_at})
        return True

    def mark_succeeded(self, job_id: str, result_json: str) -> None:
        """결과를 저장소에 쓰고 그 위치를 실은 SUCCEEDED를 보낸다."""
        finished_at = envelope.utc_now()
        location = retry_until(lambda: self._results.save(self.job_id, self.attempt_id, result_json),
                               self._abort, "결과 저장", self.job_id)
        self._send({"status": "SUCCEEDED", "startedAt": self._started_at, "finishedAt": finished_at,
                    "resultLocation": location})
        self._finish()

    def mark_failed(self, job_id: str, error_message: str) -> None:
        """사유를 실은 FAILED를 보낸다. 사유는 워커가 사용자용 문구로 맞춘 값이다."""
        self._send({"status": "FAILED", "startedAt": self._started_at, "finishedAt": envelope.utc_now(),
                    "errorMessage": error_message})
        self._finish()

    def _send(self, fields: dict[str, Any]) -> None:
        """작업 번호·실행 번호를 붙여 상태 하나를 보낸다. 성공하거나 종료할 때까지 다시 시도한다."""
        payload = {"jobId": self.job_id, "attemptId": self.attempt_id,
                   **{k: v for k, v in fields.items() if v is not None}}
        retry_until(lambda: self._publisher.publish(self.job_id, payload, self._trace_id), self._abort,
                    f"상태 발행({fields['status']})", self.job_id)

    def _finish(self) -> None:
        """받은 쪽에 끝났다고 한 번만 알린다(그때 커밋한다)."""
        if not self._done:
            self._done = True
            self._on_done()

