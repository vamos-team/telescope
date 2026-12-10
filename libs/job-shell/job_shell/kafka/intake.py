"""Kafka로 작업을 받는 부분을 묶어 띄우고 닫는다(#214). main의 수명 주기가 부른다.

설정(KAFKA_JOB_TYPES)에 있는 작업 종류마다 소비자 하나를 띄우고, 상태 발행기(프로듀서)는 모두가 함께 쓴다.
닫는 순서(main):
1. stop_intake(): 새 요청을 받지 않는다.
2. worker.stop(): 실행 중 작업을 종료 대기 시간까지 기다린다. 끝난 작업은 소비자가 커밋한다.
3. close(): 아직 다시 시도 중인 발행을 멈추고(abort) 소비자·프로듀서를 닫는다. 커밋하지 못한 요청은 다시 받는다.
"""

import asyncio
import logging
import threading
from collections.abc import Callable
from typing import Any

from job_shell.config import Settings
from job_shell.jobs.files import FileSource
from job_shell.jobs.models import JobType
from job_shell.jobs.worker import JobWorker
from job_shell.kafka.cancel import CancelledJobs
from job_shell.kafka.consumer import ConsumerLike, JobRequestConsumer
from job_shell.kafka.status import DlqPublisher, ProducerLike, ResultStore, StatusPublisher
from job_shell.kafka.topics import consumer_group

logger = logging.getLogger(__name__)

CLOSE_TIMEOUT_SECONDS = 10.0


def consumer_config(settings: Settings, job_type: JobType) -> dict[str, Any]:
    """작업 종류 하나의 소비자 설정(job-queue.md Q4, kafka.md 4장 기본값과 같은 뜻).

    - 자동 커밋을 끄고 처리 뒤 직접 커밋한다. 새 그룹은 처음부터 읽는다.
    - 파드 이름이 있으면 고정 ID(`{파드}-{종류}`)로 붙는다. 같은 파드가 세션 시간 안에 다시 뜨면 리밸런스 없이 원래
      파티션을 받는다(KIP-345).
    - poll 간격 상한은 리밸런스 대기보다 길게 둔다. 넘겨주기 전에 기다리는 동안 그룹에서 쫓겨나지 않게.
    """
    session_ms = settings.kafka_session_timeout_ms
    config: dict[str, Any] = {
        "bootstrap.servers": settings.kafka_bootstrap_servers,
        "group.id": consumer_group(job_type),
        "client.id": f"job-shell-{settings.pod_name or 'local'}-{job_type.value}",
        "enable.auto.commit": False,
        "enable.auto.offset.store": False,
        "auto.offset.reset": "earliest",
        "session.timeout.ms": session_ms,
        "max.poll.interval.ms": max(int((settings.kafka_rebalance_wait_seconds + 60) * 1000), session_ms + 1000),
    }
    if settings.pod_name:
        config["group.instance.id"] = f"{settings.pod_name}-{job_type.value}"
    return config


def producer_config(settings: Settings) -> dict[str, Any]:
    """상태 발행기 설정. backend-common 프로듀서와 같게 멱등·acks=all이다(브로커가 늘어도 그대로 맞는 값)."""
    return {
        "bootstrap.servers": settings.kafka_bootstrap_servers,
        "client.id": f"job-shell-{settings.pod_name or 'local'}-status",
        "enable.idempotence": True,
        "acks": "all",
        "linger.ms": 5,
    }


def cancel_consumer_config(settings: Settings) -> dict[str, Any]:
    """취소 토픽 소비자 설정. 파드마다 다른 그룹으로 모든 메시지를 읽고(압축 상태 토픽), 오프셋을 커밋하지 않는다.
    붙일 때 처음부터 읽으므로 그룹의 지난 오프셋에 기대지 않는다."""
    return {
        "bootstrap.servers": settings.kafka_bootstrap_servers,
        "group.id": f"job-shell-cancel-{settings.pod_name or 'local'}",
        "client.id": f"job-shell-{settings.pod_name or 'local'}-cancel",
        "enable.auto.commit": False,
        "enable.auto.offset.store": False,
        "auto.offset.reset": "earliest",
    }


def _confluent_consumer(config: dict[str, Any]) -> ConsumerLike:
    """실제 librdkafka 소비자를 만든다."""
    from confluent_kafka import Consumer

    return Consumer(config)


class _ConfluentCancelConsumer:
    """취소 토픽을 처음부터 읽는 librdkafka 소비자 래퍼(CancelConsumerLike). 커밋하지 않고 assign으로 모든 파티션을 받는다."""

    def __init__(self, config: dict[str, Any]) -> None:
        from confluent_kafka import Consumer

        self._consumer = Consumer(config)

    def assign_from_beginning(self, topic: str) -> dict[int, tuple[int, int]]:
        from confluent_kafka import OFFSET_BEGINNING, TopicPartition

        metadata = self._consumer.list_topics(topic, timeout=10)
        topic_metadata = metadata.topics.get(topic)
        # 토픽이 없거나(아직 안 만들어짐) 메타데이터 오류면 빈 할당으로 조용히 뜨지 않고 실패한다(취소를 모른 채 실행하지 않게).
        if topic_metadata is None or topic_metadata.error is not None or not topic_metadata.partitions:
            raise RuntimeError(f"취소 토픽 메타데이터를 읽지 못했습니다: topic={topic} error={getattr(topic_metadata, 'error', 'no-topic')}")
        partitions = list(topic_metadata.partitions)
        self._consumer.assign([TopicPartition(topic, p, OFFSET_BEGINNING) for p in partitions])
        ends: dict[int, tuple[int, int]] = {}
        for partition in partitions:
            low, high = self._consumer.get_watermark_offsets(TopicPartition(topic, partition), timeout=10)
            ends[partition] = (low, high)
        return ends

    def poll(self, timeout: float) -> Any:
        return self._consumer.poll(timeout)

    def close(self) -> None:
        self._consumer.close()


def _confluent_cancel_consumer(config: dict[str, Any]) -> Any:
    """실제 취소 토픽 소비자를 만든다."""
    return _ConfluentCancelConsumer(config)


def _confluent_producer(config: dict[str, Any]) -> ProducerLike:
    """실제 librdkafka 프로듀서를 만든다."""
    from confluent_kafka import Producer

    return Producer(config)


class KafkaIntake:
    """설정한 작업 종류의 소비자들과 상태 발행기."""

    def __init__(self, settings: Settings, worker: JobWorker, file_source: FileSource,
                 consumer_factory: Callable[[dict[str, Any]], ConsumerLike] = _confluent_consumer,
                 producer_factory: Callable[[dict[str, Any]], ProducerLike] = _confluent_producer,
                 cancel_consumer_factory: Callable[[dict[str, Any]], Any] = _confluent_cancel_consumer,
                 **consumer_options: Any) -> None:
        """
        Raises:
            ValueError: Kafka로 받기로 한 종류의 파이프라인이 등록돼 있지 않을 때(실제 모드에서 붙이지 않은 종류)
        """
        job_types = settings.kafka_job_type_list
        missing = [t.value for t in job_types if not worker.supports(t)]
        if missing:
            raise ValueError("KAFKA_JOB_TYPES의 작업이 등록돼 있지 않습니다: " + ", ".join(missing))
        self._abort = threading.Event()
        # 상태 발행기와 DLQ 발행기는 프로듀서 하나를 함께 쓴다(닫기는 상태 발행기가 맡는다).
        producer = producer_factory(producer_config(settings))
        self._publisher = StatusPublisher(producer)
        self._dlq = DlqPublisher(producer)
        self._cancelled = CancelledJobs(lambda: cancel_consumer_factory(cancel_consumer_config(settings)), self._abort)
        results = ResultStore(file_source)
        self._consumers = [
            JobRequestConsumer(t, worker, self._publisher, results, self._dlq, self._cancelled,
                               lambda t=t: consumer_factory(consumer_config(settings, t)), self._abort,
                               settings.kafka_rebalance_wait_seconds, **consumer_options)
            for t in job_types
        ]

    @property
    def job_types(self) -> list[JobType]:
        """Kafka로 받는 작업 종류."""
        return [c.job_type for c in self._consumers]

    def start(self) -> None:
        """소비자들을 띄운다. 워커를 먼저 시작한 뒤 부른다.

        요청을 받기 전에 취소 토픽을 그 시점 끝까지 읽어(catch_up), 독 요청이 다시 와도 이미 취소를 알고 건너뛰게 한다(Q7 5).
        """
        self._cancelled.catch_up()
        self._cancelled.start()
        for consumer in self._consumers:
            consumer.start()
        logger.info("Kafka로 작업을 받는다: %s", ", ".join(t.value for t in self.job_types))

    def stop_intake(self) -> None:
        """새 요청을 더 받지 않는다. 끝난 작업의 커밋은 계속한다."""
        for consumer in self._consumers:
            consumer.stop_intake()

    async def close(self) -> None:
        """다시 시도 중인 발행을 멈추고 소비자·발행기를 닫는다. 소비자 닫기는 블로킹이라 스레드에서 한다."""
        self._abort.set()
        await asyncio.gather(*(asyncio.to_thread(c.close, CLOSE_TIMEOUT_SECONDS) for c in self._consumers))
        await asyncio.to_thread(self._cancelled.close, CLOSE_TIMEOUT_SECONDS)
        await asyncio.to_thread(self._publisher.close)
