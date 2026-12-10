"""취소된 작업 추적(#807, job-queue.md Q7): 구독 전 끝까지 읽기(catch_up), 압축 tombstone, 계속 갱신."""
import threading

from job_shell.kafka.cancel import CancelledJobs


class Message:
    def __init__(self, partition, offset, key, value):
        self._p, self._o, self._k, self._v = partition, offset, key, value

    def partition(self):
        return self._p

    def offset(self):
        return self._o

    def key(self):
        return self._k

    def value(self):
        return self._v

    def error(self):
        return None


class FakeCancelConsumer:
    def __init__(self):
        self.log = []
        self.pos = 0
        self.closed = False
        self.all_expired = 0

    def add(self, key, value=b"{}"):
        self.log.append((key, value))

    def assign_from_beginning(self, topic):
        # (low, high). all_expired로 보관 기간 지난 빈 파티션(low==high>0)을 흉내 낸다
        low = self.all_expired
        return {0: (low, low + len(self.log))}

    def poll(self, timeout):
        if self.pos < len(self.log):
            key, value = self.log[self.pos]
            m = Message(0, self.pos, key, value)
            self.pos += 1
            return m
        threading.Event().wait(min(timeout, 0.01))
        return None

    def close(self):
        self.closed = True


def test_catch_up_reads_cancellations_to_end():
    consumer = FakeCancelConsumer()
    consumer.add(b"7")
    consumer.add(b"9")
    cancelled = CancelledJobs(lambda: consumer, threading.Event(), poll_timeout=0.01)

    cancelled.catch_up()

    assert cancelled.contains(7) and cancelled.contains(9)
    assert not cancelled.contains(8)


def test_empty_topic_catches_up_immediately():
    cancelled = CancelledJobs(lambda: FakeCancelConsumer(), threading.Event(), poll_timeout=0.01)

    cancelled.catch_up()

    assert not cancelled.contains(1)


def test_tombstone_undoes_cancellation():
    consumer = FakeCancelConsumer()
    consumer.add(b"7")
    consumer.add(b"7", None)   # 압축 tombstone: 취소를 거둔다
    cancelled = CancelledJobs(lambda: consumer, threading.Event(), poll_timeout=0.01)

    cancelled.catch_up()

    assert not cancelled.contains(7)


def test_expired_partition_with_no_records_catches_up():
    consumer = FakeCancelConsumer()
    consumer.all_expired = 10   # low == high == 10, 레코드 없음(보관 기간 지남)
    cancelled = CancelledJobs(lambda: consumer, threading.Event(), poll_timeout=0.01)

    cancelled.catch_up()   # 무한 대기하지 않고 바로 끝난다

    assert not cancelled.contains(1)


def test_catch_up_stops_when_aborted():
    consumer = FakeCancelConsumer()
    consumer.add(b"7")
    consumer.add(b"9")
    abort = threading.Event()
    abort.set()
    cancelled = CancelledJobs(lambda: consumer, abort, poll_timeout=0.01)

    cancelled.catch_up()   # 종료 신호면 끝까지 읽지 않고 멈춘다

    assert not cancelled.contains(7)
