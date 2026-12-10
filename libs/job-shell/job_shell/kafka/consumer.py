"""작업 요청 소비자(#214, docs/backend/job-queue.md Q4).

작업 종류마다 소비자 그룹(`job-shell-<종류>`) 하나와 전용 스레드 하나를 둔다. librdkafka 소비자는 스레드 안전하지 않아
소비자 객체는 그 스레드에서만 만진다. 다른 스레드(워커)는 끝난 작업을 큐(`_done`)로 알려 줄 뿐이다.

한 파티션에서 한 번에 한 작업:
1. 메시지를 받으면 그 파티션을 멈춘다(pause). 멈춘 파티션에서도 poll은 계속하므로 그룹에서 쫓겨나지 않는다.
2. 요청을 워커(실행 자리, #579)에 넘긴다. 자리가 차 있으면 워커 큐에서 기다린다.
3. 워커가 최종 상태를 발행하면(브로커 확인까지) 끝난 것으로 알려 온다.
4. 그 메시지 다음 오프셋을 커밋하고, 그 위치로 되감은(seek) 뒤 파티션을 재개한다. 되감기는 멈추는 동안 버려졌을 수 있는
   미리 받은 메시지를 다시 받기 위해서다(건너뛰지 않게).

커밋 전에 파드가 죽으면 같은 요청을 다른 파드가 다시 받는다(최소 한 번 실행). 파티션이 다른 파드로 넘어갈 때(리밸런스)는
그 파티션의 실행 중 작업이 끝나기를 상한(kafka_rebalance_wait_seconds)까지 기다린 뒤 넘겨준다.
"""

import logging
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from job_shell.jobs.models import JobType
from job_shell.jobs.worker import JobWorker, QueuedJob, WorkerUnavailableError
from job_shell.kafka import envelope
from job_shell.kafka.cancel import CancelledJobs
from job_shell.kafka.envelope import InvalidEnvelopeError
from job_shell.kafka.requests import InvalidRequestError, parse, research_job_id
from job_shell.kafka.status import Aborted, DlqPublisher, KafkaStatusSink, ResultStore, StatusPublisher, retry_until
from job_shell.kafka.topics import KAFKA_REQUEST_TOPICS

logger = logging.getLogger(__name__)

# 읽을 수 없는 요청에 남기는 사유(job-queue.md Q7). 다시 받아도 같으므로 다시 시도하지 않는다
UNREADABLE_MESSAGE = "작업 요청을 읽지 못했습니다."
POLL_TIMEOUT_SECONDS = 0.5


class ConsumerLike(Protocol):
    """confluent_kafka.Consumer 중 쓰는 부분. 시험에서는 가짜로 바꾼다."""

    def subscribe(self, topics: list[str], on_assign: Callable[..., None], on_revoke: Callable[..., None]) -> None: ...

    def poll(self, timeout: float) -> Any: ...

    def pause(self, partitions: list[Any]) -> None: ...

    def resume(self, partitions: list[Any]) -> None: ...

    def seek(self, partition: Any) -> None: ...

    def commit(self, offsets: list[Any], asynchronous: bool) -> Any: ...

    def assignment(self) -> list[Any]: ...

    def close(self) -> None: ...


# (토픽, 파티션) → 오프셋을 담은 TopicPartition. 시험에서는 가짜로 바꾼다
PartitionFactory = Callable[[str, int, int], Any]


def _confluent_partition(topic: str, partition: int, offset: int) -> Any:
    """실제 librdkafka TopicPartition을 만든다."""
    from confluent_kafka import TopicPartition

    return TopicPartition(topic, partition, offset)


@dataclass
class _InFlight:
    """파티션 하나에서 실행 중인 요청."""

    offset: int
    job_id: int
    done: threading.Event = field(default_factory=threading.Event)


class JobRequestConsumer:
    """작업 종류 하나의 요청 토픽을 소비한다."""

    def __init__(self, job_type: JobType, worker: JobWorker, publisher: StatusPublisher, results: ResultStore,
                 dlq: DlqPublisher, cancelled: CancelledJobs, consumer_factory: Callable[[], ConsumerLike],
                 abort: threading.Event, rebalance_wait: float,
                 partition_factory: PartitionFactory = _confluent_partition,
                 poll_timeout: float = POLL_TIMEOUT_SECONDS) -> None:
        """소비자 객체는 소비 스레드 안에서 consumer_factory로 만든다(스레드 안전하지 않음)."""
        self.job_type = job_type
        self._topic = KAFKA_REQUEST_TOPICS[job_type]
        self._worker = worker
        self._publisher = publisher
        self._results = results
        self._dlq = dlq
        self._cancelled = cancelled
        self._consumer_factory = consumer_factory
        self._abort = abort
        self._rebalance_wait = rebalance_wait
        self._tp = partition_factory
        self._poll_timeout = poll_timeout
        self._inflight: dict[tuple[str, int], _InFlight] = {}
        self._done: queue.Queue[tuple[tuple[str, int], _InFlight]] = queue.Queue()
        self._intake_stopped = threading.Event()
        self._closing = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """소비 스레드를 시작한다."""
        self._thread = threading.Thread(target=self._run, name=f"kafka-{self.job_type.value}", daemon=True)
        self._thread.start()

    def stop_intake(self) -> None:
        """새 요청을 더 받지 않는다. 실행 중 작업이 끝나면 커밋은 계속한다(정상 종료 때 끝난 작업을 다시 돌리지 않게)."""
        self._intake_stopped.set()

    def close(self, timeout: float) -> None:
        """끝난 작업을 커밋하고 소비자를 닫는다. 고정 ID라 닫아도 바로 리밸런스되지 않고, 같은 파드가 다시 뜨면 원래
        파티션을 받는다. 커밋하지 못한 요청은 다시 받는다."""
        self._closing.set()
        if self._thread is not None:
            self._thread.join(timeout)
            if self._thread.is_alive():
                logger.warning("Kafka 소비 스레드가 제때 끝나지 않았다: job_type=%s", self.job_type.value)

    # ---- 소비 스레드 ----------------------------------------------------------------------------------------

    def _run(self) -> None:
        """소비 스레드 본체: 끝난 작업 커밋 → 받기를 닫을 때까지 되풀이하고, 끝나면 소비자를 닫는다."""
        consumer = self._consumer_factory()
        consumer.subscribe([self._topic], on_assign=self._on_assign,
                           on_revoke=lambda c, partitions: self._on_revoke(c, partitions))
        paused_all = False
        try:
            while not self._closing.is_set():
                self._apply_done(consumer)
                if self._intake_stopped.is_set() and not paused_all:
                    consumer.pause(consumer.assignment())
                    paused_all = True
                message = consumer.poll(self._poll_timeout)
                if message is None:
                    continue
                if message.error():
                    logger.warning("Kafka 소비 오류: job_type=%s error=%s", self.job_type.value, message.error())
                    continue
                if self._intake_stopped.is_set():
                    continue  # 커밋하지 않았으므로 다시 뜬 파드나 다른 파드가 받는다
                self._receive(consumer, message)
            self._apply_done(consumer)
        except Exception:
            logger.exception("Kafka 소비 스레드가 멈췄다: job_type=%s", self.job_type.value)
        finally:
            # 닫으면 librdkafka가 리밸런스 콜백(on_revoke)을 부른다. 아직 안 끝난 작업은 워커가 이미 놓았으므로(종료 대기
            # 초과) 기다리지 않는다. 커밋하지 않은 요청은 다시 받는다
            self._inflight.clear()
            try:
                consumer.close()
            except Exception:
                logger.exception("Kafka 소비자를 닫지 못했다: job_type=%s", self.job_type.value)

    def _receive(self, consumer: ConsumerLike, message: Any) -> None:
        """요청 하나를 받아 그 파티션을 멈추고 워커에 넘긴다. 읽을 수 없는 요청은 FAILED를 남기고 넘어간다."""
        key = (message.topic(), message.partition())
        offset = message.offset()
        consumer.pause([self._tp(key[0], key[1], offset)])
        try:
            job_id = research_job_id(message.key())
        except InvalidRequestError as e:
            # 상태를 알릴 작업 번호가 없다. DLQ로 옮긴다(원래 메시지 보존, job-queue.md Q7). 발행 재시도가 소비 스레드를
            # 막지 않게 별도 스레드에서 하고, 끝나면 완료를 알려 소비 스레드가 커밋·재개한다(읽을 수 없는 요청과 같은 방식).
            logger.warning("작업 번호가 없는 요청을 DLQ로 옮긴다: topic=%s partition=%s offset=%s reason=%s",
                           key[0], key[1], offset, e)
            flight = _InFlight(offset=offset, job_id=-1)
            self._inflight[key] = flight
            threading.Thread(target=self._dlq_only, args=(key, flight, message.key(), message.value(), str(e)),
                             name=f"kafka-dlq-{key[1]}-{offset}", daemon=True).start()
            return
        if self._cancelled.contains(job_id):
            # research가 독 메시지로 끝내 취소한 작업이다. 실행하지 않고 DLQ로 옮긴다(job-queue.md Q7 4).
            logger.info("취소된 작업이라 실행하지 않고 DLQ로 옮긴다: job_id=%s", job_id)
            cancelled_flight = _InFlight(offset=offset, job_id=job_id)
            self._inflight[key] = cancelled_flight
            threading.Thread(target=self._dlq_only,
                             args=(key, cancelled_flight, message.key(), message.value(), "취소된 작업"),
                             name=f"kafka-cancelled-{job_id}", daemon=True).start()
            return
        flight = _InFlight(offset=offset, job_id=job_id)
        self._inflight[key] = flight

        def on_done() -> None:
            flight.done.set()
            self._done.put((key, flight))

        trace_id: str | None = None
        try:
            env = envelope.read(message.value())
            trace_id = env.trace_id
            parsed = parse(self.job_type, job_id, env)
        except (InvalidEnvelopeError, InvalidRequestError) as e:
            logger.warning("읽을 수 없는 작업 요청: job_id=%s job_type=%s reason=%s", job_id, self.job_type.value, e)
            sink = self._sink(job_id, trace_id, on_done)
            threading.Thread(target=self._fail_unreadable, args=(sink, message.key(), message.value(), str(e)),
                             name=f"kafka-unreadable-{job_id}", daemon=True).start()
            return
        sink = self._sink(job_id, trace_id, on_done)
        try:
            self._worker.submit(QueuedJob(job_type=self.job_type, context=parsed.context, payload=parsed.payload,
                                          sink=sink, redeliverable=True))
        except WorkerUnavailableError:
            # 종료 중이다. 커밋하지 않고 멈춘 채 두면 다시 뜬 파드나 다른 파드가 받는다
            logger.info("종료 중이라 요청을 실행하지 않았다(다시 전달 대기): job_id=%s", job_id)
            self._inflight.pop(key, None)

    def _sink(self, job_id: int, trace_id: str | None, on_done: Callable[[], None]) -> KafkaStatusSink:
        """실행 한 번의 상태 발행기를 만든다(실행 번호가 새로 정해진다)."""
        return KafkaStatusSink(job_id, trace_id, self._publisher, self._results, on_done, self._abort)

    def _dlq_only(self, key: tuple[str, int], flight: "_InFlight", original_key: Any, original_value: Any,
                  reason: str) -> None:
        """작업 번호가 없는 요청을 DLQ로만 옮긴다(상태를 알릴 곳이 없다). 성공하면 완료를 알려 소비 스레드가 커밋·재개한다.
        종료 중이면 커밋하지 않아 다시 뜬 파드나 다른 파드가 다시 받는다."""
        try:
            retry_until(lambda: self._dlq.publish(key[0], original_key, original_value, reason),
                        self._abort, "DLQ 발행", -1)
        except Aborted:
            logger.info("종료 중이라 DLQ에 남기지 못했다(다시 전달 대기): topic=%s offset=%s", key[0], flight.offset)
            return
        flight.done.set()
        self._done.put((key, flight))

    def _fail_unreadable(self, sink: KafkaStatusSink, original_key: Any, original_value: Any, reason: str) -> None:
        """읽을 수 없는 요청을 DLQ로 옮기고(원래 메시지 보존) 실패를 남긴다(job-queue.md Q7).
        research는 현재 실행 번호의 최종 상태만 반영하므로(Q5) RUNNING을 먼저 보내고 같은 번호로 FAILED를 보낸다."""
        try:
            retry_until(lambda: self._dlq.publish(self._topic, original_key, original_value, reason),
                        self._abort, "DLQ 발행", sink.job_id)
            sink.mark_running(str(sink.job_id))
            sink.mark_failed(str(sink.job_id), UNREADABLE_MESSAGE)
        except Aborted:
            logger.info("종료 중이라 읽을 수 없는 요청을 DLQ·실패로 남기지 못했다(다시 전달 대기): job_id=%s", sink.job_id)

    def _apply_done(self, consumer: ConsumerLike) -> None:
        """끝난 작업의 오프셋을 커밋하고 파티션을 재개한다. 이미 넘겨준 파티션의 늦은 완료는 무시한다."""
        while True:
            try:
                key, flight = self._done.get_nowait()
            except queue.Empty:
                return
            if self._inflight.get(key) is not flight:
                continue  # 리밸런스로 넘겨준 뒤 끝났다. 새 주인이 다시 실행하고, research는 실행 번호로 거른다
            self._commit_and_resume(consumer, key, flight.offset)

    def _commit_and_resume(self, consumer: ConsumerLike, key: tuple[str, int], offset: int) -> None:
        """받은 메시지 다음 오프셋을 커밋하고, 그 위치로 되감아 파티션을 재개한다."""
        next_offset = self._tp(key[0], key[1], offset + 1)
        try:
            consumer.commit(offsets=[next_offset], asynchronous=False)
        except Exception as e:
            # 리밸런스 중이면 실패할 수 있다. 새 주인이 다시 받고, research는 끝난 작업에 온 상태를 무시한다(D5)
            logger.warning("오프셋 커밋 실패: topic=%s partition=%s offset=%s reason=%s", key[0], key[1], offset + 1,
                           type(e).__name__)
        self._inflight.pop(key, None)
        try:
            consumer.seek(next_offset)
            consumer.resume([self._tp(key[0], key[1], offset + 1)])
        except Exception as e:
            logger.warning("파티션 재개 실패: topic=%s partition=%s reason=%s", key[0], key[1], type(e).__name__)

    def _on_assign(self, consumer: ConsumerLike, partitions: list[Any]) -> None:
        """받은 파티션을 기록만 한다. 새로 받은 파티션은 멈추지 않은 상태로 시작한다."""
        logger.info("파티션을 받았다: job_type=%s partitions=%s", self.job_type.value,
                    [p.partition for p in partitions])

    def _on_revoke(self, consumer: ConsumerLike, partitions: list[Any]) -> None:
        """넘겨줄 파티션의 실행 중 작업이 끝나기를 상한까지 기다리고, 끝난 것은 커밋한 뒤 넘겨준다(Q4 "넘겨주기 전에 기다림")."""
        keys = [(p.topic, p.partition) for p in partitions]
        waiting = [] if self._closing.is_set() else [self._inflight[k] for k in keys if k in self._inflight]
        if waiting:
            logger.info("파티션을 넘겨주기 전에 실행 중 작업 %d건을 기다린다: job_type=%s", len(waiting), self.job_type.value)
        deadline = time.monotonic() + self._rebalance_wait
        for flight in waiting:
            flight.done.wait(max(0.0, deadline - time.monotonic()))
        self._apply_done(consumer)
        for k in keys:
            flight = self._inflight.pop(k, None)
            if flight is not None:
                logger.warning("끝나지 않은 작업을 넘겨준다(새 주인이 다시 실행): job_id=%s", flight.job_id)

