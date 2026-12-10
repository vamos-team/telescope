"""취소된 작업 추적(#807, job-queue.md Q7).

research가 독 메시지로 끝낸 작업을 취소 토픽(`telescope.job.cancelled`, 압축)에 올린다. 모든 파드가 이 토픽을 처음부터
읽어 취소된 작업 번호를 메모리에 들고, 그 작업 요청을 받으면 실행하지 않고 DLQ로 남긴다(소비는 `consumer.py`).

- 파드가 뜰 때 `catch_up()`으로 토픽을 그 시점 끝까지 읽은 뒤 요청 토픽을 구독한다(Q7 5). 그래서 독 요청이 다시 와도
  이미 취소를 알고 건너뛴다.
- `start()` 뒤에는 새 취소 이벤트를 계속 반영한다.
- 압축 토픽이라 작업마다 마지막 값만 남는다. 값이 비면(tombstone) 취소를 거둔 것으로 본다.
"""
from __future__ import annotations

import logging
import threading
from typing import Any, Protocol

from job_shell.kafka.requests import InvalidRequestError, research_job_id
from job_shell.kafka.topics import CANCEL_TOPIC

logger = logging.getLogger(__name__)


class CancelConsumerLike(Protocol):
    """취소 토픽 소비자 중 쓰는 부분. 시험에서는 가짜로 바꾼다."""

    def assign_from_beginning(self, topic: str) -> dict[int, tuple[int, int]]:
        """토픽의 모든 파티션을 처음부터 읽도록 붙이고, 파티션별 (low, high) 오프셋을 돌려준다.
        토픽이 없거나 메타데이터 오류면 예외를 던져 시작을 실패시킨다(취소를 모른 채 뜨지 않게)."""
        ...

    def poll(self, timeout: float) -> Any: ...

    def close(self) -> None: ...


class CancelledJobs:
    """취소된 작업 번호를 들고 있는다. 요청 소비자들이 공유하며 `contains`로 확인한다."""

    def __init__(self, consumer_factory: Any, abort: threading.Event, poll_timeout: float = 0.5) -> None:
        self._consumer_factory = consumer_factory
        self._abort = abort
        self._poll_timeout = poll_timeout
        self._ids: set[int] = set()
        self._lock = threading.Lock()
        self._consumer: CancelConsumerLike | None = None
        self._ends: dict[int, tuple[int, int]] = {}
        self._seen: dict[int, int] = {}
        self._thread: threading.Thread | None = None

    def contains(self, job_id: int) -> bool:
        with self._lock:
            return job_id in self._ids

    def catch_up(self) -> None:
        """취소 토픽을 그 시점 끝까지 읽어 취소된 작업을 모은다. 요청을 구독하기 전에 부른다(Q7 5)."""
        self._consumer = self._consumer_factory()
        self._ends = self._consumer.assign_from_beginning(CANCEL_TOPIC)
        while not self._caught_up():
            if self._abort.is_set():
                return
            message = self._consumer.poll(self._poll_timeout)
            if message is None or message.error():
                continue
            self._apply(message)

    def start(self) -> None:
        """끝까지 읽은 뒤, 새 취소 이벤트를 계속 반영하는 스레드를 띄운다."""
        self._thread = threading.Thread(target=self._run, name="kafka-cancel", daemon=True)
        self._thread.start()

    def close(self, timeout: float) -> None:
        """갱신 스레드를 끝내고 소비자를 닫는다."""
        if self._thread is not None:
            self._thread.join(timeout)
            if self._thread.is_alive():
                logger.warning("취소 토픽 소비 스레드가 제때 끝나지 않았다")
        if self._consumer is not None:
            try:
                self._consumer.close()
            except Exception:
                logger.exception("취소 토픽 소비자를 닫지 못했다")

    def _run(self) -> None:
        try:
            while not self._abort.is_set():
                message = self._consumer.poll(self._poll_timeout)
                if message is None or message.error():
                    continue
                self._apply(message)
        except Exception:
            logger.exception("취소 토픽 소비 스레드가 멈췄다")

    def _apply(self, message: Any) -> None:
        """취소 이벤트 하나를 반영한다. 키가 작업 번호다. 값이 비면(tombstone) 취소를 거둔다(압축)."""
        try:
            job_id = research_job_id(message.key())
        except InvalidRequestError:
            logger.warning("작업 번호가 없는 취소 이벤트를 건너뛴다: partition=%s offset=%s",
                           message.partition(), message.offset())
            self._seen[message.partition()] = message.offset()
            return
        with self._lock:
            if message.value() is None:
                self._ids.discard(job_id)
            else:
                self._ids.add(job_id)
        self._seen[message.partition()] = message.offset()

    def _caught_up(self) -> bool:
        """붙은 모든 파티션에서 끝 오프셋 직전까지 읽었는지. 레코드가 없는 파티션(low == high, 보관 기간이 지나
        모두 지워졌거나 비어 있음)은 이미 끝난 것으로 본다. 레코드가 있으면 마지막 오프셋(high-1)까지 읽어야 한다."""
        for partition, (low, high) in self._ends.items():
            if high <= low:
                continue
            if self._seen.get(partition, -1) < high - 1:
                return False
        return True
