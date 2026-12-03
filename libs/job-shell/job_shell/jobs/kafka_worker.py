"""Kafka에서 작업 요청을 받아 실행하는 워커(#214). 설계와 이유는 docs/backend/job-queue.md.

- 파드마다 맡을 파티션을 고정한다(Q4). 파티션 하나에서는 작업이 하나씩 차례로 돈다.
- 작업을 시작할 때 **같은 위치**를 시도 횟수와 함께 커밋하고, 끝나면 다음 위치를 커밋한다(Q5).
  도중에 죽으면 다시 뜬 파드가 그 작업을 다시 받는다.
- 상태(RUNNING·SUCCEEDED·FAILED)는 상태 토픽으로 알린다. 결과를 보낸 뒤에 커밋하므로 같은 알림이 두 번 갈 수 있고,
  research가 이미 끝난 작업의 알림을 무시한다(Q2).
"""

import json
import logging
import threading
import time
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from confluent_kafka import OFFSET_BEGINNING, Consumer, KafkaError, KafkaException, Message, Producer, TopicPartition
from pydantic import ValidationError

from job_shell.jobs.models import JobStatus, JobType
from job_shell.jobs.pipeline import JobContext, PipelineError
from job_shell.jobs.registry import PipelineRegistry
from job_shell.jobs.router import REQUEST_MODELS, context_args, payload_of
from job_shell.jobs.service import make_context
from job_shell.jobs.worker import GENERIC_ERROR_MESSAGE, TIMEOUT_ERROR_MESSAGE, safe_message

logger = logging.getLogger(__name__)

STATUS_TOPIC = "telescope.job.status-changed"
DEAD_LETTER_TOPIC = "telescope.job.dead-letter"
GROUP_ID = "job-worker"

MAX_ATTEMPTS = 2
# 파티션마다 기억하는 끝낸 작업 수. 커밋 메타데이터 한도(기본 4096바이트) 안에 들어간다
RECENT_JOBS = 50
SEND_TIMEOUT_SECONDS = 10.0

INTERRUPTED_MESSAGE = "작업이 반복해서 중단되어 처리하지 못했습니다. 다시 시도해 주세요."
UNSUPPORTED_MESSAGE = "아직 지원하지 않는 작업입니다."
INVALID_REQUEST_MESSAGE = "작업 요청 형식이 올바르지 않습니다."
RESULT_TOO_LARGE_MESSAGE = "작업 결과가 너무 커서 전달하지 못했습니다."


def request_topic(job_type: JobType) -> str:
    """작업 종류의 요청 토픽 이름."""
    return f"telescope.job.{job_type.value}-requested"


@dataclass
class _Outgoing:
    """보낼 메시지 하나."""

    topic: str
    key: str
    value: str


@dataclass
class _Run:
    """실행 중인 작업 하나. 파이프라인 스레드가 result나 error를 채운다."""

    job_id: str
    trace_id: str
    offset: int
    started_at: float
    thread: threading.Thread | None = None
    result: dict[str, Any] | None = None
    error: str | None = None
    expired: bool = False  # 시간 상한을 넘겨 이미 실패로 끝냈다. 스레드가 끝날 때까지 자리만 차지한다


@dataclass
class _Partition:
    """이 파드가 맡은 파티션의 상태. 커밋 메타데이터로 저장하고 시작할 때 되살린다."""

    topic: str
    number: int
    job_type: JobType
    attempt_offset: int = -1  # attempt가 가리키는 위치
    attempt: int = 0
    recent: list[str] = field(default_factory=list)
    run: _Run | None = None
    # 끝난 작업의 마무리: outbox를 모두 보낸 뒤 commit_to를 커밋한다
    outbox: list[_Outgoing] = field(default_factory=list)
    commit_to: int | None = None
    retry_at: float = 0.0
    paused: bool = False

    @property
    def busy(self) -> bool:
        """새 작업을 받을 수 없는 상태인지."""
        return self.run is not None or self.commit_to is not None

    def at(self, offset: int, metadata: Mapping[str, Any] | None = None) -> TopicPartition:
        """이 파티션의 위치. metadata가 있으면 커밋에 함께 적는다."""
        if metadata is None:
            return TopicPartition(self.topic, self.number, offset)
        return TopicPartition(self.topic, self.number, offset, json.dumps(metadata))


class KafkaJobWorker:
    """요청 토픽을 읽어 파이프라인을 실행한다. Kafka와의 통신은 스레드 하나가 모두 맡는다."""

    def __init__(
        self,
        bootstrap_servers: str,
        job_types: Iterable[JobType],
        registry: PipelineRegistry,
        concurrency: int,
        *,
        worker_count: int = 1,
        worker_index: int = 0,
        shutdown_timeout: float = 20.0,
        time_limits: Mapping[JobType, float] | None = None,
        retry_delay: float = 2.0,
    ) -> None:
        self._servers = bootstrap_servers
        self._job_types = list(job_types)
        self._registry = registry
        self._concurrency = concurrency
        self._worker_count = worker_count
        self._worker_index = worker_index
        self._shutdown_timeout = shutdown_timeout
        self._time_limits = dict(time_limits or {})
        self._retry_delay = retry_delay

        self._partitions: dict[tuple[str, int], _Partition] = {}
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None
        self._consumer: Consumer | None = None
        self._producer: Producer | None = None

    def start(self) -> None:
        """Kafka 스레드를 띄운다. 브로커가 아직 없어도 기동을 막지 않고 연결될 때까지 다시 시도한다."""
        self._thread = threading.Thread(target=self._run_forever, name="kafka-jobs", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """새 작업을 받지 않고, 실행 중인 작업을 shutdown_timeout까지 기다린다. 못 끝낸 작업은 다음 파드가 다시 받는다."""
        self._stopping.set()
        if self._thread is not None:
            self._thread.join(self._shutdown_timeout + SEND_TIMEOUT_SECONDS)

    # --- Kafka 스레드 ---

    def _run_forever(self) -> None:
        """연결한 뒤 종료 신호가 올 때까지 돈다."""
        self._consumer = Consumer({
            "bootstrap.servers": self._servers,
            "group.id": GROUP_ID,
            "enable.auto.commit": False,
            "auto.offset.reset": "earliest",
        })
        self._producer = Producer({
            "bootstrap.servers": self._servers,
            "enable.idempotence": True,
            "acks": "all",
            "message.timeout.ms": int(SEND_TIMEOUT_SECONDS * 1000),
        })
        while not self._stopping.is_set():
            try:
                self._assign()
                break
            except KafkaException as e:
                logger.warning("작업 대기열 연결 실패, 다시 시도한다: %s", e)
                self._stopping.wait(self._retry_delay)
        while not self._stopping.is_set():
            try:
                self._tick()
            except Exception:
                logger.exception("작업 대기열 처리 중 예상하지 못한 오류")
                self._stopping.wait(self._retry_delay)
        self._shutdown()

    def _assign(self) -> None:
        """맡은 파티션을 정하고 커밋된 위치와 기록을 읽어 그 자리부터 시작한다.

        저장된 위치를 라이브러리가 읽게 두면(OFFSET_STORED) 새 브로커에서 첫 조회가 실패했을 때 다시 시도하지 않고
        멈춘다. 그래서 직접 읽고, 실패하면 처음부터 다시 한다.
        """
        owned: dict[tuple[str, int], _Partition] = {}
        for job_type in self._job_types:
            topic = request_topic(job_type)
            metadata = self._consumer.list_topics(topic, timeout=SEND_TIMEOUT_SECONDS).topics[topic]
            if metadata.error is not None:
                raise KafkaException(metadata.error)
            for number in metadata.partitions:
                if number % self._worker_count == self._worker_index:
                    owned[topic, number] = _Partition(topic, number, job_type)
        positions = []
        if owned:
            committed = self._consumer.committed(
                [TopicPartition(p.topic, p.number) for p in owned.values()], timeout=SEND_TIMEOUT_SECONDS)
            for tp in committed:
                if tp.error is not None:
                    raise KafkaException(tp.error)
                partition = owned[tp.topic, tp.partition]
                saved = _read_metadata(tp.metadata)
                partition.recent = saved.get("recent", [])
                partition.attempt = saved.get("attempt", 0)
                partition.attempt_offset = tp.offset
                positions.append(partition.at(tp.offset if tp.offset >= 0 else OFFSET_BEGINNING))
        self._partitions = owned
        self._consumer.assign(positions)
        logger.info("작업 대기열 시작: 파티션 %s", sorted(owned))

    def _tick(self) -> None:
        """끝난 작업을 마무리하고, 자리가 있으면 새 요청을 하나 받는다."""
        for partition in self._partitions.values():
            self._check_run(partition)
            self._finish(partition)
        self._update_pauses()
        message = self._consumer.poll(0.2)
        if message is None:
            return
        if message.error():
            logger.warning("작업 요청 수신 오류: %s", message.error())
            return
        self._receive(message)

    def _full(self) -> bool:
        """실행 자리가 모두 찼는지."""
        return sum(p.run is not None for p in self._partitions.values()) >= self._concurrency

    def _update_pauses(self) -> None:
        """받을 수 없는 파티션은 멈추고, 받을 수 있게 되면 다시 연다."""
        full = self._full()
        for partition in self._partitions.values():
            paused = full or partition.busy
            if paused != partition.paused:
                (self._consumer.pause if paused else self._consumer.resume)([TopicPartition(partition.topic, partition.number)])
                partition.paused = paused

    def _receive(self, message: Message) -> None:
        """요청 하나를 확인하고 시작한다. 시작하지 못할 요청은 사유를 알리고 넘어간다."""
        partition = self._partitions[message.topic(), message.partition()]
        offset = message.offset()
        if partition.busy or self._full():
            self._consumer.seek(partition.at(offset))  # 멈추기 직전에 받아 둔 메시지. 자리가 나면 다시 받는다
            return
        raw = (message.value() or b"").decode("utf-8", errors="replace")
        try:
            envelope = json.loads(raw)
            job_id = str(int(envelope["payload"]["jobId"]))
            request = envelope["payload"]["request"]
            trace_id = str(envelope.get("traceId") or uuid.uuid4())
        except (ValueError, KeyError, TypeError, AttributeError):
            # 작업 번호를 알 수 없어 research에 알릴 수 없다
            logger.error("읽을 수 없는 작업 요청을 dead-letter로 옮긴다: %s[%d]@%d", partition.topic, partition.number, offset)
            self._skip(partition, offset, [_Outgoing(DEAD_LETTER_TOPIC, f"{partition.topic}-{offset}", raw)])
            return
        if job_id in partition.recent:
            logger.info("이미 끝낸 작업이라 건너뛴다: job_id=%s", job_id)
            self._skip(partition, offset, [])
            return

        def reject(reason: str, *extra: _Outgoing) -> None:
            logger.warning("작업을 시작하지 않고 실패로 끝낸다: job_id=%s, reason=%s", job_id, reason)
            self._skip(partition, offset, [_status(job_id, trace_id, JobStatus.FAILED, error=reason), *extra], job_id)

        attempt = (partition.attempt if partition.attempt_offset == offset else 0) + 1
        if attempt > MAX_ATTEMPTS:
            reject(INTERRUPTED_MESSAGE, _Outgoing(DEAD_LETTER_TOPIC, job_id, raw))
            return
        if not self._registry.supports(partition.job_type):
            reject(UNSUPPORTED_MESSAGE)
            return
        try:
            body = REQUEST_MODELS[partition.job_type].model_validate(request)
        except ValidationError as e:
            # 입력값은 남기지 않는다
            logger.warning("작업 요청 형식 오류: job_id=%s, %s", job_id, [(x["loc"], x["type"]) for x in e.errors()])
            reject(INVALID_REQUEST_MESSAGE)
            return
        try:
            self._send(_status(job_id, trace_id, JobStatus.RUNNING))
            self._consumer.commit(
                offsets=[partition.at(offset, {"attempt": attempt, "recent": partition.recent})], asynchronous=False)
        except KafkaException as e:
            logger.warning("작업 시작을 기록하지 못해 다시 시도한다: job_id=%s, %s", job_id, e)
            self._consumer.seek(partition.at(offset))
            self._stopping.wait(self._retry_delay)
            return
        partition.attempt, partition.attempt_offset = attempt, offset
        run = _Run(job_id, trace_id, offset, time.monotonic())
        run.thread = threading.Thread(
            target=self._execute, name=f"pipeline-{job_id}", daemon=True,
            args=(run, partition.job_type, make_context(job_id, **context_args(body)), payload_of(body)))
        partition.run = run
        logger.info("작업 시작: job_id=%s, attempt=%d", job_id, attempt)
        run.thread.start()

    def _execute(self, run: _Run, job_type: JobType, context: JobContext, payload: dict[str, Any]) -> None:
        """파이프라인을 실행해 결과나 실패 사유를 run에 남긴다(파이프라인 스레드)."""
        try:
            result = self._registry.get(job_type)(context, payload)
            json.dumps(result)  # 보낼 수 있는 값인지 확인
            run.result = result
        except PipelineError as e:
            logger.warning("파이프라인 실패: job_id=%s", run.job_id)
            run.error = safe_message(e.user_message)
        except Exception:
            logger.exception("파이프라인 예외: job_id=%s", run.job_id)
            run.error = GENERIC_ERROR_MESSAGE

    def _check_run(self, partition: _Partition) -> None:
        """실행 중인 작업이 끝났거나 시간 상한을 넘겼으면 마무리를 예약한다."""
        run = partition.run
        if run is None:
            return
        if not run.thread.is_alive():
            partition.run = None
            if run.expired:
                return  # 이미 실패로 알렸다. 늦게 온 결과는 버린다
            if run.error is None:
                outgoing = _status(run.job_id, run.trace_id, JobStatus.SUCCEEDED, result=run.result)
            else:
                outgoing = _status(run.job_id, run.trace_id, JobStatus.FAILED, error=run.error)
            self._skip(partition, run.offset, [outgoing], run.job_id)
            return
        limit = self._time_limits.get(partition.job_type)
        if limit is not None and not run.expired and time.monotonic() - run.started_at > limit:
            logger.warning("실행 시간 상한 초과: job_id=%s, limit=%s초", run.job_id, limit)
            run.expired = True
            self._skip(partition, run.offset,
                       [_status(run.job_id, run.trace_id, JobStatus.FAILED, error=TIMEOUT_ERROR_MESSAGE)], run.job_id)

    def _skip(self, partition: _Partition, offset: int, outgoing: list[_Outgoing], job_id: str | None = None) -> None:
        """이 요청을 마무리하도록 예약한다: 알림을 보낸 뒤 다음 위치로 넘어간다. job_id가 있으면 끝낸 작업으로 기억한다."""
        if job_id is not None:
            partition.recent = [*partition.recent, job_id][-RECENT_JOBS:]
        partition.outbox = outgoing
        partition.commit_to = offset + 1

    def _finish(self, partition: _Partition) -> None:
        """예약된 마무리를 한다. 브로커 장애로 실패하면 결과를 들고 있다가 다시 시도한다(파이프라인은 다시 돌리지 않는다)."""
        if partition.commit_to is None or time.monotonic() < partition.retry_at:
            return
        try:
            while partition.outbox:
                self._send(partition.outbox[0])
                partition.outbox.pop(0)
            self._consumer.commit(
                offsets=[partition.at(partition.commit_to, {"recent": partition.recent})], asynchronous=False)
        except KafkaException as e:
            logger.warning("작업 마무리 실패, 다시 시도한다: %s[%d], %s", partition.topic, partition.number, e)
            partition.retry_at = time.monotonic() + self._retry_delay
            return
        partition.commit_to = None

    def _send(self, outgoing: _Outgoing) -> None:
        """메시지를 보내고 브로커가 받을 때까지 기다린다. 결과가 크기 제한을 넘으면 실패 알림으로 바꿔 보낸다.

        Raises:
            KafkaException: 보내지 못했다. 다시 보내도 된다.
        """
        try:
            self._produce(outgoing)
        except KafkaException as e:
            if e.args[0].code() != KafkaError.MSG_SIZE_TOO_LARGE or outgoing.topic != STATUS_TOPIC:
                raise
            logger.error("작업 결과가 크기 제한을 넘었다: job_id=%s, %d자", outgoing.key, len(outgoing.value))
            trace_id = json.loads(outgoing.value)["traceId"]
            self._produce(_status(outgoing.key, trace_id, JobStatus.FAILED, error=RESULT_TOO_LARGE_MESSAGE))

    def _produce(self, outgoing: _Outgoing) -> None:
        """메시지 하나를 보내고 결과를 확인한다."""
        errors: list[KafkaError | None] = []
        self._producer.produce(outgoing.topic, outgoing.value.encode(), outgoing.key,
                               on_delivery=lambda error, _: errors.append(error))
        self._producer.flush(SEND_TIMEOUT_SECONDS + 1)
        if not errors:
            raise KafkaException(KafkaError(KafkaError._TIMED_OUT))
        if errors[0] is not None:
            raise KafkaException(errors[0])

    def _shutdown(self) -> None:
        """실행 중인 작업을 기다려 마무리하고, 못 끝낸 작업은 시도 횟수를 되돌려 다음 파드에 넘긴다."""
        deadline = time.monotonic() + self._shutdown_timeout
        while any(p.busy for p in self._partitions.values()) and time.monotonic() < deadline:
            for partition in self._partitions.values():
                self._check_run(partition)
                self._finish(partition)
            time.sleep(0.05)
        for partition in self._partitions.values():
            run = partition.run
            if run is None or run.expired:
                continue
            logger.warning("종료 대기 시간 초과, 다음 파드가 다시 실행한다: job_id=%s", run.job_id)
            metadata = {"attempt": partition.attempt - 1, "recent": partition.recent}
            try:
                self._consumer.commit(offsets=[partition.at(run.offset, metadata)], asynchronous=False)
            except KafkaException as e:
                logger.warning("시도 횟수를 되돌리지 못함: job_id=%s, %s", run.job_id, e)
        self._consumer.close()


def _read_metadata(metadata: str | None) -> dict[str, Any]:
    """커밋에 적어 둔 기록. 없거나 읽을 수 없으면 빈 값."""
    try:
        value = json.loads(metadata or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _status(job_id: str, trace_id: str, status: JobStatus, *, result: dict[str, Any] | None = None,
            error: str | None = None) -> _Outgoing:
    """작업 상태 알림. 봉투 모양은 docs/backend/kafka.md 3장이다."""
    envelope = {
        "eventId": str(uuid.uuid4()),
        "eventType": "job.status-changed",
        "eventVersion": 1,
        "occurredAt": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "traceId": trace_id,
        "payload": {"jobId": int(job_id), "status": status.value, "result": result, "errorMessage": error},
    }
    return _Outgoing(STATUS_TOPIC, job_id, json.dumps(envelope, ensure_ascii=False))
