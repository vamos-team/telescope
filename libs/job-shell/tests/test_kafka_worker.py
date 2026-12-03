"""Kafka 작업 워커(#214). 브로커는 librdkafka에 들어 있는 모의 브로커라 Docker가 필요 없다."""

import json
import threading
import time
from collections.abc import Callable, Iterator

import pytest
from confluent_kafka import Consumer, KafkaError, KafkaException, Producer, TopicPartition

from conftest import PREDICTION_BODY, make_settings, registry_with, wait_until
from job_shell.jobs import kafka_worker
from job_shell.jobs.kafka_worker import DEAD_LETTER_TOPIC, STATUS_TOPIC, KafkaJobWorker, request_topic
from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import PipelineError
from job_shell.jobs.registry import PipelineRegistry
from job_shell.main import build_kafka_worker

TOPIC = request_topic(JobType.PREDICTION)


class Broker:
    """모의 브로커와, 요청을 넣고 알림을 읽는 도구."""

    def __init__(self) -> None:
        self._holder = Producer({"test.mock.num.brokers": 1, "log_level": 0})
        node = next(iter(self._holder.list_topics(timeout=5).brokers.values()))
        self.servers = f"{node.host}:{node.port}"
        self.producer = Producer({"bootstrap.servers": self.servers, "log_level": 0})
        for topic in (TOPIC, STATUS_TOPIC, DEAD_LETTER_TOPIC):
            self.producer.list_topics(topic, timeout=5)  # 없는 토픽은 조회할 때 만들어진다
        self._reader = Consumer({"bootstrap.servers": self.servers, "group.id": "test", "enable.auto.commit": False,
                                 "fetch.wait.max.ms": 10, "log_level": 0})
        self._values: dict[str, list[str]] = {STATUS_TOPIC: [], DEAD_LETTER_TOPIC: []}
        self._reader.assign([TopicPartition(t, n, 0) for t in self._values
                             for n in self._reader.list_topics(t, timeout=5).topics[t].partitions])

    def send(self, job_id: int, request: dict | None = None, partition: int = 0) -> None:
        payload = {"jobId": job_id, "request": PREDICTION_BODY if request is None else request}
        self.send_raw(json.dumps({"traceId": f"trace-{job_id}", "payload": payload}), partition)

    def send_raw(self, value: str, partition: int = 0) -> None:
        self.producer.produce(TOPIC, value.encode(), partition=partition)
        assert self.producer.flush(5) == 0

    def read(self, topic: str) -> list[str]:
        """토픽에 지금까지 쌓인 값. 파티션 안에서는 순서가 지켜진다."""
        while (m := self._reader.poll(0.05)) is not None:
            assert m.error() is None
            self._values[m.topic()].append(m.value().decode())
        return self._values[topic]

    def statuses(self, job_id: int) -> list[dict]:
        payloads = [json.loads(v)["payload"] for v in self.read(STATUS_TOPIC)]
        return [p for p in payloads if p["jobId"] == job_id]

    def names(self, job_id: int) -> list[str]:
        return [p["status"] for p in self.statuses(job_id)]


@pytest.fixture
def broker() -> Iterator[Broker]:
    broker = Broker()
    yield broker
    broker._reader.close()


@pytest.fixture
def make_worker(broker) -> Iterator[Callable[..., KafkaJobWorker]]:
    workers: list[KafkaJobWorker] = []

    def _make(fn=None, registry: PipelineRegistry | None = None, concurrency: int = 2, **options) -> KafkaJobWorker:
        options = {"shutdown_timeout": 0.3, "retry_delay": 0.1, **options}
        worker = KafkaJobWorker(broker.servers, [JobType.PREDICTION], registry or registry_with(fn), concurrency, **options)
        workers.append(worker)
        worker.start()
        return worker

    yield _make
    for worker in workers:
        worker.stop()


def crash(worker: KafkaJobWorker) -> None:
    """강제 종료를 흉내 낸다: 마무리(커밋·알림) 없이 Kafka 연결만 끊는다."""
    worker._shutdown = worker._consumer.close
    worker.stop()


def ok(ctx, payload):
    return {"ok": ctx.job_id}


def test_runs_job_and_reports_status(broker, make_worker):
    seen = []
    make_worker(lambda ctx, payload: seen.append((ctx, payload)) or {"answer": "좋음"})
    broker.send(1)
    wait_until(lambda: broker.names(1) == ["RUNNING", "SUCCEEDED"], 10)
    ctx, payload = seen[0]
    assert (ctx.job_id, str(ctx.as_of_date)) == ("1", "2026-06-30")
    assert ctx.allowed_document_version_ids == frozenset()
    assert "as_of_date" not in payload
    assert broker.statuses(1)[-1]["result"] == {"answer": "좋음"}
    assert json.loads(broker.read(STATUS_TOPIC)[0])["traceId"] == "trace-1"


def test_crashed_job_reruns_then_gives_up_and_moves_on(broker, make_worker):
    release, started = threading.Event(), []

    def hang_first(ctx, payload):
        started.append(ctx.job_id)
        if ctx.job_id == "1":
            release.wait(30)
        return {}

    broker.send(1)
    broker.send(2)
    for attempt in (1, 2):
        worker = make_worker(hang_first)
        wait_until(lambda: started.count("1") == attempt, 10)
        crash(worker)
    make_worker(hang_first)
    wait_until(lambda: broker.names(2) == ["RUNNING", "SUCCEEDED"], 10)
    release.set()
    assert started == ["1", "1", "2"]
    assert broker.statuses(1)[-1]["errorMessage"] == kafka_worker.INTERRUPTED_MESSAGE
    wait_until(lambda: broker.read(DEAD_LETTER_TOPIC) != [])
    assert json.loads(broker.read(DEAD_LETTER_TOPIC)[0])["payload"]["jobId"] == 1


def test_graceful_stop_does_not_use_up_attempts(broker, make_worker):
    release, started = threading.Event(), []

    def hang(ctx, payload):
        started.append(ctx.job_id)
        release.wait(30)
        return {}

    broker.send(1)
    for count in (1, 2, 3):  # 시도 한도(2)보다 많이 재배포해도 계속 다시 실행한다
        worker = make_worker(hang)
        wait_until(lambda: len(started) == count, 10)
        worker.stop()
    release.set()
    make_worker(ok)
    wait_until(lambda: broker.names(1)[-1] == "SUCCEEDED", 10)


def test_duplicate_request_is_skipped_even_after_restart(broker, make_worker):
    runs = []
    fn = lambda ctx, payload: runs.append(ctx.job_id) or {}  # noqa: E731
    worker = make_worker(fn)
    broker.send(1)
    broker.send(1)
    broker.send(2)
    wait_until(lambda: runs == ["1", "2"], 10)
    wait_until(lambda: not any(p.busy for p in worker._partitions.values()))
    worker.stop()
    broker.send(1)
    broker.send(3)
    make_worker(fn)
    wait_until(lambda: runs == ["1", "2", "3"], 10)


@pytest.mark.parametrize("error, message", [
    (PipelineError("자료가 부족합니다."), "자료가 부족합니다."),
    (RuntimeError("secret"), kafka_worker.GENERIC_ERROR_MESSAGE),
])
def test_pipeline_failure_is_final(broker, make_worker, error, message):
    def fail(ctx, payload):
        raise error

    make_worker(fail)
    broker.send(1)
    wait_until(lambda: broker.names(1) == ["RUNNING", "FAILED"], 10)
    assert broker.statuses(1)[-1]["errorMessage"] == message


def test_unstartable_requests_fail_without_blocking(broker, make_worker):
    make_worker(ok)
    broker.send_raw("not json")
    broker.send(1, {"predictionRunId": "x"})
    broker.send(2)
    wait_until(lambda: broker.names(2) == ["RUNNING", "SUCCEEDED"], 10)
    wait_until(lambda: broker.read(DEAD_LETTER_TOPIC) == ["not json"])
    assert broker.names(1) == ["FAILED"]
    assert broker.statuses(1)[0]["errorMessage"] == kafka_worker.INVALID_REQUEST_MESSAGE


def test_unsupported_type_fails_immediately(broker, make_worker):
    make_worker(registry=PipelineRegistry())
    broker.send(1)
    wait_until(lambda: broker.names(1) == ["FAILED"], 10)
    assert broker.statuses(1)[0]["errorMessage"] == kafka_worker.UNSUPPORTED_MESSAGE


def test_time_limit_fails_job_and_drops_late_result(broker, make_worker):
    release = threading.Event()

    def slow(ctx, payload):
        if ctx.job_id == "1":
            release.wait(30)
        return {}

    make_worker(slow, time_limits={JobType.PREDICTION: 0.3})
    broker.send(1)
    broker.send(2)
    wait_until(lambda: broker.names(1) == ["RUNNING", "FAILED"], 10)
    assert broker.names(2) == []  # 멈춘 작업이 끝날 때까지 같은 파티션의 다음 작업은 기다린다
    release.set()
    wait_until(lambda: broker.names(2) == ["RUNNING", "SUCCEEDED"], 10)
    assert broker.names(1) == ["RUNNING", "FAILED"]


def test_result_is_kept_while_broker_is_down(broker, make_worker):
    runs, down = [], threading.Event()
    worker = make_worker(lambda ctx, payload: runs.append(1) or down.set() or {})
    produce, failures = worker._produce, []

    def flaky(outgoing):
        if down.is_set() and len(failures) < 3:
            failures.append(1)
            raise KafkaException(KafkaError(KafkaError._ALL_BROKERS_DOWN))
        produce(outgoing)

    worker._produce = flaky
    broker.send(1)
    wait_until(lambda: broker.names(1) == ["RUNNING", "SUCCEEDED"], 10)
    assert (len(runs), len(failures)) == (1, 3)


def test_too_large_result_becomes_failure(broker, make_worker):
    make_worker(lambda ctx, payload: {"text": "x" * 1_200_000})
    broker.send(1)
    wait_until(lambda: broker.names(1) == ["RUNNING", "FAILED"], 10)
    assert broker.statuses(1)[-1]["errorMessage"] == kafka_worker.RESULT_TOO_LARGE_MESSAGE


def test_concurrency_limit_across_partitions(broker, make_worker):
    running, peak, lock = [], [], threading.Lock()

    def track(ctx, payload):
        with lock:
            running.append(1)
            peak.append(len(running))
        time.sleep(0.3)
        with lock:
            running.pop()
        return {}

    make_worker(track, concurrency=2)
    for job_id in range(8):
        broker.send(job_id, partition=job_id % 4)
    wait_until(lambda: all(broker.names(i) == ["RUNNING", "SUCCEEDED"] for i in range(8)), 20)
    assert max(peak) == 2


def test_workers_split_partitions(broker, make_worker):
    runs = {0: [], 1: []}
    for index in (0, 1):
        make_worker(lambda ctx, payload, i=index: runs[i].append(ctx.job_id) or {}, worker_count=2, worker_index=index)
    for job_id in range(4):
        broker.send(job_id, partition=job_id)
    wait_until(lambda: len(runs[0]) + len(runs[1]) == 4, 10)
    assert (sorted(runs[0]), sorted(runs[1])) == (["0", "2"], ["1", "3"])


def test_settings(db_path):
    assert build_kafka_worker(make_settings(db_path), PipelineRegistry()) is None
    on = {"kafka_bootstrap_servers": "kafka:9092", "kafka_job_types": "prediction, analysis"}
    assert make_settings(db_path, **on).kafka_enabled_types == [JobType.PREDICTION, JobType.ANALYSIS]
    assert make_settings(db_path, **on, kafka_worker_count=3, hostname="agent-2").kafka_partition_owner == 2
    for bad in (
        {"kafka_job_types": "prediction"},  # 주소 없음
        {**on, "kafka_job_types": "predict"},  # 모르는 종류
        {**on, "kafka_worker_count": 2, "hostname": "laptop"},  # 파드 번호를 알 수 없음
        {**on, "kafka_worker_count": 2, "hostname": "agent-2"},  # 번호가 범위 밖
    ):
        with pytest.raises(ValueError):
            make_settings(db_path, **bad)
