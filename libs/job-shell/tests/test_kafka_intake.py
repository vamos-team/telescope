"""Kafka로 받은 작업(#214, docs/backend/job-queue.md Q4·Q5·Q7). 브로커 대신 가짜 소비자·프로듀서로 흐름을 본다.

실제 브로커로 하는 통합 시험(죽였다 살려도 끝나는지 등)은 job-queue.md 5장 6번에서 한다.
"""

import asyncio
import json
import threading
from dataclasses import dataclass
from pathlib import Path

import pytest

from conftest import ANALYSIS_BODY, make_settings, registry_with
from job_shell.db import init_db
from job_shell.jobs.files import LocalFileSource
from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import PipelineError
from job_shell.jobs.registry import PipelineRegistry
from job_shell.jobs.repository import JobRepository
from job_shell.jobs.worker import JobWorker
from job_shell.kafka import envelope, requests
from job_shell.kafka.consumer import UNREADABLE_MESSAGE
from job_shell.kafka.intake import KafkaIntake, consumer_config, producer_config
from job_shell.kafka.topics import DLQ_TOPIC, STATUS_TOPIC

TOPIC = "telescope.job.analysis-requested"


# ---- 가짜 브로커 ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class TP:
    topic: str
    partition: int
    offset: int = -1001


class Message:
    def __init__(self, partition: int, offset: int, key: bytes | None, value: bytes | None) -> None:
        self._partition, self._offset, self._key, self._value = partition, offset, key, value

    def topic(self) -> str:
        return TOPIC

    def partition(self) -> int:
        return self._partition

    def offset(self) -> int:
        return self._offset

    def key(self) -> bytes | None:
        return self._key

    def value(self) -> bytes | None:
        return self._value

    def error(self) -> None:
        return None


class FakeConsumer:
    """파티션별 로그와 읽는 위치를 흉내 낸다. 멈춘 파티션에서는 내주지 않고, seek한 위치부터 다시 내준다."""

    def __init__(self, partitions: int = 2) -> None:
        self.logs: dict[int, list[Message]] = {p: [] for p in range(partitions)}
        self.position = {p: 0 for p in range(partitions)}
        self.paused: set[int] = set()
        self.commits: list[tuple[int, int]] = []
        self.closed = False
        self.revoke_request: list[int] | None = None
        self.revoked: list[int] = []
        self._lock = threading.Lock()
        self._callbacks: dict = {}

    def add(self, partition: int, key: bytes | None, value: bytes | None) -> None:
        with self._lock:
            log = self.logs[partition]
            log.append(Message(partition, len(log), key, value))

    def subscribe(self, topics, on_assign, on_revoke) -> None:
        assert topics == [TOPIC]
        self._callbacks = {"assign": on_assign, "revoke": on_revoke}
        on_assign(self, [TP(TOPIC, p) for p in self.logs])

    def poll(self, timeout: float):
        if self.revoke_request is not None:
            parts, self.revoke_request = self.revoke_request, None
            self._callbacks["revoke"](self, [TP(TOPIC, p) for p in parts])
            self.revoked += parts
        with self._lock:
            for p, log in self.logs.items():
                if p in self.paused or p in self.revoked:
                    continue
                if self.position[p] < len(log):
                    message = log[self.position[p]]
                    self.position[p] += 1
                    return message
        threading.Event().wait(min(timeout, 0.01))
        return None

    def pause(self, partitions) -> None:
        self.paused |= {p.partition for p in partitions}

    def resume(self, partitions) -> None:
        self.paused -= {p.partition for p in partitions}

    def seek(self, partition) -> None:
        self.position[partition.partition] = partition.offset

    def commit(self, offsets, asynchronous: bool) -> None:
        assert asynchronous is False
        self.commits += [(o.partition, o.offset) for o in offsets]

    def assignment(self):
        return [TP(TOPIC, p) for p in self.logs if p not in self.revoked]

    def close(self) -> None:
        # librdkafka처럼 닫을 때 받은 파티션을 넘겨준다(on_revoke)
        self._callbacks["revoke"](self, self.assignment())
        self.closed = True


class FakeCancelConsumer:
    """취소 토픽을 흉내 낸다. 미리 넣은 취소 이벤트를 처음부터 내주고, 끝 오프셋을 돌려준다."""

    def __init__(self) -> None:
        self.log: list[tuple[bytes | None, bytes | None]] = []
        self.pos = 0
        self.closed = False

    def add(self, key: bytes | None, value: bytes | None = b"{}") -> None:
        self.log.append((key, value))

    def assign_from_beginning(self, topic):
        return {0: (0, len(self.log))}

    def poll(self, timeout: float):
        if self.pos < len(self.log):
            key, value = self.log[self.pos]
            message = Message(0, self.pos, key, value)
            self.pos += 1
            return message
        threading.Event().wait(min(timeout, 0.01))
        return None

    def close(self) -> None:
        self.closed = True


class FakeProducer:
    """보낸 상태 이벤트를 모은다. fail_next만큼 배달 실패를 돌려준다."""

    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.dlq: list[dict] = []
        self.fail_next = 0
        self.flushed = False
        self._pending: list = []
        self._lock = threading.Lock()

    def produce(self, topic, value, key, headers, on_delivery) -> None:
        assert topic in (STATUS_TOPIC, DLQ_TOPIC)
        with self._lock:
            if self.fail_next > 0:
                self.fail_next -= 1
                self._pending.append((on_delivery, "broker down", None))
            elif topic == DLQ_TOPIC:
                # DLQ는 원래 메시지를 그대로 싣는다. 원래 토픽·사유를 헤더에 남긴다
                self.dlq.append({"key": key, "value": value, "headers": dict(headers)})
                self._pending.append((on_delivery, None, None))
            else:
                event = json.loads(value)
                assert dict(headers)["traceId"] == event["traceId"] and key == str(event["payload"]["jobId"])
                self._pending.append((on_delivery, None, event))

    def poll(self, timeout: float) -> int:
        with self._lock:
            pending, self._pending = self._pending, []
        for callback, error, event in pending:
            if event is not None:
                self.sent.append(event)
            callback(error, None)
        return len(pending)

    def flush(self, timeout: float) -> int:
        self.flushed = True
        return 0

    def statuses(self, job_id: int) -> list[dict]:
        return [e["payload"] for e in self.sent if e["payload"]["jobId"] == job_id]


def request(body: dict = ANALYSIS_BODY, trace_id: str = "trace-1", **overrides) -> bytes:
    data = {"eventId": "e1", "eventType": "job.requested", "eventVersion": 1, "occurredAt": "2026-12-09T00:00:00Z",
            "traceId": trace_id, "payload": body, **overrides}
    return json.dumps(data).encode()


# ---- 준비 ----------------------------------------------------------------------------------------------------


class Harness:
    def __init__(self, tmp_path: Path, pipeline, *, rebalance_wait: float = 5.0, shutdown_timeout: float = 5.0,
                 cancelled: list[int] = ()) -> None:
        db = str(tmp_path / "jobs.db")
        init_db(db)
        self.files = tmp_path / "files"
        self.settings = make_settings(db, kafka_bootstrap_servers="kafka:9092", kafka_job_types="analysis",
                                      file_storage_dir=str(self.files), pod_name="agent-0",
                                      kafka_rebalance_wait_seconds=rebalance_wait)
        self.worker = JobWorker(JobRepository(db), registry_with(pipeline), 2, shutdown_timeout=shutdown_timeout,
                                store_retry_attempts=1, store_retry_delay=0, pending_retry_interval=0.05)
        self.consumer = FakeConsumer()
        self.producer = FakeProducer()
        self.cancel_consumer = FakeCancelConsumer()
        for job_id in cancelled:
            self.cancel_consumer.add(str(job_id).encode())
        self.configs: list[dict] = []

        def consumer_factory(config):
            self.configs.append(config)
            return self.consumer

        self.intake = KafkaIntake(self.settings, self.worker, LocalFileSource(str(self.files)),
                                  consumer_factory=consumer_factory, producer_factory=lambda c: self.producer,
                                  cancel_consumer_factory=lambda c: self.cancel_consumer,
                                  partition_factory=TP, poll_timeout=0.01)

    def start(self) -> None:
        self.worker.start()
        self.intake.start()

    async def stop(self) -> None:
        self.intake.stop_intake()
        await self.worker.stop()
        await self.intake.close()


async def until(condition, timeout: float = 5.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not condition():
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError("timeout waiting for condition")
        await asyncio.sleep(0.01)


# ---- 흐름 ----------------------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_runs_request_publishes_status_then_commits(tmp_path):
    seen = {}

    def pipeline(ctx, payload):
        seen["ctx"], seen["payload"] = ctx, payload
        return {"schemaVersion": 1, "review": {"ok": True}}

    h = Harness(tmp_path, pipeline)
    h.consumer.add(0, b"41", request())
    h.start()
    await until(lambda: h.consumer.commits == [(0, 1)])

    statuses = h.producer.statuses(41)
    assert [s["status"] for s in statuses] == ["RUNNING", "SUCCEEDED"]
    assert statuses[0]["attemptId"] == statuses[1]["attemptId"]
    assert "startedAt" in statuses[0] and "finishedAt" in statuses[1] and "errorMessage" not in statuses[1]
    location = statuses[1]["resultLocation"]
    assert location == f"job-results/41/{statuses[0]['attemptId']}.json"
    assert json.loads((h.files / location).read_text()) == {"schemaVersion": 1, "review": {"ok": True}}
    assert all(e["traceId"] == "trace-1" for e in h.producer.sent)
    # 범위는 HTTP와 같은 규칙으로 고정하고, 작업 번호는 research 작업 번호다
    assert seen["ctx"].job_id == "41" and str(seen["ctx"].as_of_date) == "2026-06-30"
    assert seen["ctx"].allowed_document_version_ids == frozenset({"v1", "v2"})
    assert seen["ctx"].data_version.id == 3 and "as_of_date" not in seen["payload"]
    assert h.consumer.position[0] == 1 and 0 not in h.consumer.paused
    await h.stop()


@pytest.mark.asyncio
async def test_one_job_at_a_time_per_partition(tmp_path):
    running = []
    release = threading.Event()

    def pipeline(ctx, payload):
        running.append(ctx.job_id)
        release.wait(5)
        return {"schemaVersion": 1, "review": {}}

    h = Harness(tmp_path, pipeline)
    h.consumer.add(0, b"1", request())
    h.consumer.add(0, b"2", request())
    h.start()
    await until(lambda: running == ["1"])
    await asyncio.sleep(0.1)
    assert running == ["1"] and h.consumer.commits == []  # 같은 파티션의 다음 요청은 앞 요청이 끝나야 받는다
    release.set()
    await until(lambda: h.consumer.commits == [(0, 1), (0, 2)])
    assert running == ["1", "2"]
    await h.stop()


@pytest.mark.asyncio
async def test_pipeline_failure_publishes_failed_and_commits(tmp_path):
    def pipeline(ctx, payload):
        raise PipelineError("문서를 찾을 수 없습니다.")

    h = Harness(tmp_path, pipeline)
    h.consumer.add(1, b"7", request())
    h.start()
    await until(lambda: h.consumer.commits == [(1, 1)])
    statuses = h.producer.statuses(7)
    assert [s["status"] for s in statuses] == ["RUNNING", "FAILED"]
    assert statuses[1]["errorMessage"] == "문서를 찾을 수 없습니다." and "resultLocation" not in statuses[1]
    await h.stop()


@pytest.mark.parametrize("value", [
    b"not json",
    request(eventType="job.other"),
    request(eventVersion=2),
    request(body={**ANALYSIS_BODY, "asOfDate": "2026-04-01"}),   # 허용 문서가 기준 시점 뒤(서버 규칙 위반)
    b"[" * 100_000 + b"]" * 100_000,                              # 너무 깊은 중첩(RecursionError)
])
@pytest.mark.asyncio
async def test_unreadable_request_fails_with_same_attempt_and_commits(tmp_path, value):
    h = Harness(tmp_path, lambda ctx, payload: pytest.fail("실행하면 안 된다"))
    h.consumer.add(0, b"9", value)
    h.start()
    await until(lambda: h.consumer.commits == [(0, 1)])
    statuses = h.producer.statuses(9)
    # research는 현재 실행 번호의 최종 상태만 반영하므로 RUNNING을 먼저 보낸다
    assert [s["status"] for s in statuses] == ["RUNNING", "FAILED"]
    assert statuses[0]["attemptId"] == statuses[1]["attemptId"]
    assert statuses[1]["errorMessage"] == UNREADABLE_MESSAGE
    # 원래 메시지를 DLQ에 그대로 남기고 원래 토픽을 헤더에 적는다(Q7)
    assert len(h.producer.dlq) == 1
    assert h.producer.dlq[0]["value"] == value
    assert h.producer.dlq[0]["headers"]["original-topic"] == "telescope.job.analysis-requested"
    assert h.producer.dlq[0]["headers"]["reason"]
    await h.stop()


@pytest.mark.asyncio
async def test_consumer_keeps_running_after_unreadable_request(tmp_path):
    h = Harness(tmp_path, lambda ctx, payload: {"schemaVersion": 1, "review": {}})
    h.consumer.add(0, b"11", b"[" * 100_000 + b"]" * 100_000)
    h.consumer.add(0, b"12", request())
    h.start()
    await until(lambda: h.consumer.commits == [(0, 1), (0, 2)])
    assert [s["status"] for s in h.producer.statuses(12)] == ["RUNNING", "SUCCEEDED"]
    await h.stop()


@pytest.mark.asyncio
async def test_request_without_job_number_is_skipped(tmp_path):
    h = Harness(tmp_path, lambda ctx, payload: pytest.fail("실행하면 안 된다"))
    h.consumer.add(0, None, request())
    h.consumer.add(0, b"abc", request())
    h.start()
    await until(lambda: h.consumer.commits == [(0, 1), (0, 2)])
    assert h.producer.sent == []
    # 상태를 알릴 작업 번호가 없어도 원래 메시지는 DLQ로 옮긴다(Q7)
    assert len(h.producer.dlq) == 2
    assert all(m["headers"]["original-topic"] == "telescope.job.analysis-requested" for m in h.producer.dlq)


@pytest.mark.asyncio
async def test_cancelled_job_is_not_run_and_goes_to_dlq(tmp_path):
    h = Harness(tmp_path, lambda ctx, payload: pytest.fail("취소된 작업은 실행하면 안 된다"), cancelled=[9])
    h.consumer.add(0, b"9", request())
    h.start()
    await until(lambda: h.consumer.commits == [(0, 1)])
    assert h.producer.sent == []                       # 상태를 내지 않는다(이미 research가 끝냄)
    assert len(h.producer.dlq) == 1                    # 원래 메시지는 DLQ로
    assert h.producer.dlq[0]["headers"]["reason"] == "취소된 작업"
    await h.stop()
    await h.stop()


@pytest.mark.asyncio
async def test_status_publish_failure_is_retried_and_commit_waits(tmp_path):
    h = Harness(tmp_path, lambda ctx, payload: {"schemaVersion": 1, "review": {}})
    h.producer.fail_next = 2
    h.consumer.add(0, b"5", request())
    h.start()
    await until(lambda: h.consumer.commits == [(0, 1)], timeout=10)
    assert [s["status"] for s in h.producer.statuses(5)] == ["RUNNING", "SUCCEEDED"]
    await h.stop()


# ---- 종료·리밸런스 ----------------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_shutdown_leaves_unfinished_request_uncommitted_without_failed(tmp_path):
    started = threading.Event()
    release = threading.Event()

    def pipeline(ctx, payload):
        started.set()
        release.wait(5)
        return {"schemaVersion": 1, "review": {}}

    h = Harness(tmp_path, pipeline, shutdown_timeout=0.2, rebalance_wait=30)
    h.consumer.add(0, b"3", request())
    h.start()
    await until(started.is_set)
    loop = asyncio.get_running_loop()
    began = loop.time()
    await h.stop()
    # 닫을 때 넘겨주는 파티션의 놓아 준 작업을 리밸런스 상한(30초)까지 기다리지 않는다
    assert loop.time() - began < 5
    release.set()
    # 다른 파드가 다시 받아야 하므로 FAILED를 남기지 않고 커밋하지 않는다
    assert [s["status"] for s in h.producer.statuses(3)] == ["RUNNING"]
    assert h.consumer.commits == [] and h.consumer.closed and h.producer.flushed


@pytest.mark.asyncio
async def test_shutdown_waits_for_running_job_and_commits_it(tmp_path):
    release = threading.Event()

    def pipeline(ctx, payload):
        release.wait(5)
        return {"schemaVersion": 1, "review": {}}

    h = Harness(tmp_path, pipeline, shutdown_timeout=5)
    h.consumer.add(0, b"4", request())
    h.start()
    await until(lambda: len(h.producer.statuses(4)) == 1)
    h.consumer.add(1, b"6", request())   # 받지 않을 요청
    h.intake.stop_intake()
    threading.Timer(0.1, release.set).start()
    await h.worker.stop()
    await h.intake.close()
    assert [s["status"] for s in h.producer.statuses(4)] == ["RUNNING", "SUCCEEDED"]
    assert h.consumer.commits == [(0, 1)] and h.producer.statuses(6) == []


@pytest.mark.asyncio
async def test_revoke_waits_for_running_job_before_handing_over(tmp_path):
    release = threading.Event()

    def pipeline(ctx, payload):
        release.wait(5)
        return {"schemaVersion": 1, "review": {}}

    h = Harness(tmp_path, pipeline)
    h.consumer.add(0, b"8", request())
    h.start()
    await until(lambda: len(h.producer.statuses(8)) == 1)
    threading.Timer(0.2, release.set).start()
    h.consumer.revoke_request = [0]
    await until(lambda: h.consumer.revoked == [0])
    assert h.consumer.commits == [(0, 1)]   # 넘겨주기 전에 끝나 커밋했다
    await h.stop()


@pytest.mark.asyncio
async def test_revoke_hands_over_unfinished_job_after_wait_limit(tmp_path):
    release = threading.Event()

    def pipeline(ctx, payload):
        release.wait(5)
        return {"schemaVersion": 1, "review": {}}

    h = Harness(tmp_path, pipeline, rebalance_wait=0.1)
    h.consumer.add(0, b"10", request())
    h.start()
    await until(lambda: len(h.producer.statuses(10)) == 1)
    h.consumer.revoke_request = [0]
    await until(lambda: h.consumer.revoked == [0])
    release.set()
    await until(lambda: len(h.producer.statuses(10)) == 2)
    await asyncio.sleep(0.1)
    # 늦게 끝난 실행은 상태만 보낸다(research가 실행 번호로 거른다). 넘겨준 파티션은 커밋하지 않는다
    assert h.consumer.commits == []
    await h.stop()


# ---- 설정 ----------------------------------------------------------------------------------------------------


def test_consumer_uses_static_membership_and_manual_commit(tmp_path):
    settings = make_settings(str(tmp_path / "j.db"), kafka_bootstrap_servers="kafka:9092",
                             kafka_job_types="card-plan", file_storage_dir=str(tmp_path), pod_name="agent-1",
                             kafka_session_timeout_ms=600_000)
    config = consumer_config(settings, JobType.CARD_PLAN)
    assert config["group.id"] == "job-shell-card-plan" and config["group.instance.id"] == "agent-1-card-plan"
    assert config["enable.auto.commit"] is False and config["auto.offset.reset"] == "earliest"
    assert config["max.poll.interval.ms"] > config["session.timeout.ms"] == 600_000
    assert producer_config(settings)["acks"] == "all" and producer_config(settings)["enable.idempotence"] is True
    assert "group.instance.id" not in consumer_config(
        make_settings(str(tmp_path / "j.db"), kafka_bootstrap_servers="k:9092", kafka_job_types="analysis",
                      file_storage_dir=str(tmp_path)), JobType.ANALYSIS)


@pytest.mark.parametrize("overrides,message", [
    ({"kafka_job_types": "analysis"}, "KAFKA_BOOTSTRAP_SERVERS"),
    ({"kafka_job_types": "analysis", "kafka_bootstrap_servers": "k:9092"}, "S3_BUCKET"),
    ({"kafka_job_types": "no-such-job", "kafka_bootstrap_servers": "k:9092", "file_storage_dir": "x"}, "모르는 작업 종류"),
    # 요약(SUMMARY)은 작업 종류지만 아직 요청 토픽이 없다
    ({"kafka_job_types": "summary", "kafka_bootstrap_servers": "k:9092", "file_storage_dir": "x"}, "아직 Kafka"),
    ({"kafka_job_types": "data-sync", "kafka_bootstrap_servers": "k:9092", "file_storage_dir": "x"}, "아직 Kafka"),
])
def test_invalid_kafka_settings_fail_at_startup(tmp_path, overrides, message):
    with pytest.raises(ValueError, match=message):
        make_settings(str(tmp_path / "j.db"), **overrides)


def test_kafka_job_types_are_parsed_in_order_without_duplicates(tmp_path):
    settings = make_settings(str(tmp_path / "j.db"), kafka_bootstrap_servers="k:9092", file_storage_dir="x",
                             kafka_job_types=" card-plan, analysis ,card-plan,")
    assert settings.kafka_job_type_list == [JobType.CARD_PLAN, JobType.ANALYSIS]
    assert make_settings(str(tmp_path / "j.db")).kafka_job_type_list == []


def test_document_preparation_can_be_received_from_kafka(tmp_path):
    settings = make_settings(str(tmp_path / "j.db"), kafka_bootstrap_servers="k:9092", file_storage_dir="x",
                             kafka_job_types="document-preparation")
    assert settings.kafka_job_type_list == [JobType.DOCUMENT_PREPARATION]


def test_document_preparation_request_has_no_scope_like_http_start():
    """자료 준비(#861)는 기준 시점·허용 문서가 없다. HTTP 시작과 같이 ctx에 None으로 두고 payload는 HTTP와 같은 모양이다."""
    body = {"documentId": "11", "documentVersionId": "21", "fileStorageKey": "uploads/a.pdf",
            "title": "2026 예산서", "publishedDate": "2026-06-30"}

    parsed = requests.parse(JobType.DOCUMENT_PREPARATION, 41, envelope.read(request(body)))

    assert parsed.context.job_id == "41"
    assert parsed.context.as_of_date is None and parsed.context.allowed_document_version_ids is None
    assert parsed.context.data_version is None and dict(parsed.context.allowed_document_keys) == {}
    assert parsed.payload == {"document_id": "11", "document_version_id": "21", "file_storage_key": "uploads/a.pdf",
                              "title": "2026 예산서", "published_date": "2026-06-30"}


def test_document_preparation_request_with_path_in_version_id_is_unreadable():
    body = {"documentId": "11", "documentVersionId": "../x", "fileStorageKey": "uploads/a.pdf",
            "title": "a", "publishedDate": "2026-06-30"}

    with pytest.raises(requests.InvalidRequestError, match="documentVersionId|document_version_id"):
        requests.parse(JobType.DOCUMENT_PREPARATION, 41, envelope.read(request(body)))


def test_unregistered_job_type_fails_at_startup(tmp_path):
    db = str(tmp_path / "jobs.db")
    init_db(db)
    settings = make_settings(db, kafka_bootstrap_servers="k:9092", kafka_job_types="card-plan",
                             file_storage_dir=str(tmp_path))
    registry = PipelineRegistry()
    registry.register(JobType.ANALYSIS, lambda ctx, payload: {})   # 분석만 등록(카드 구성은 붙이지 않음)
    worker = JobWorker(JobRepository(db), registry, 1, shutdown_timeout=1, store_retry_attempts=1,
                       store_retry_delay=0, pending_retry_interval=1)
    with pytest.raises(ValueError, match="card-plan"):
        KafkaIntake(settings, worker, LocalFileSource(str(tmp_path)), consumer_factory=lambda c: FakeConsumer(),
                    producer_factory=lambda c: FakeProducer())


def test_envelope_round_trip_ignores_unknown_fields():
    value = envelope.write("job.status", 1, {"jobId": 1}, "t-1")
    data = json.loads(value)
    data["extra"] = True
    env = envelope.read(json.dumps(data))
    assert (env.event_type, env.event_version, env.trace_id, env.payload) == ("job.status", 1, "t-1", {"jobId": 1})
    assert env.occurred_at.endswith("Z")
    with pytest.raises(envelope.InvalidEnvelopeError):
        envelope.read(json.dumps({**data, "eventVersion": True}))
