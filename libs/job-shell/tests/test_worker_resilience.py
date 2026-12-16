import asyncio
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from fastapi.testclient import TestClient

from conftest import ANALYSIS_BODY, HEADERS, PREDICTION_BODY, make_settings, registry_with, wait_for, wait_until
from job_shell.db import init_db
from job_shell.jobs.models import JobStatus, JobType
from job_shell.jobs.pipeline import JobContext
from job_shell.jobs.repository import JobRepository
from job_shell.jobs.service import JobService
from job_shell.jobs.worker import JobWorker, QueuedJob, WorkerUnavailableError
from job_shell.main import create_app

JOBS = "/internal/v1/jobs"


def start_analysis(client: TestClient) -> str:
    res = client.post(f"{JOBS}/analysis", json=ANALYSIS_BODY, headers=HEADERS)
    assert res.status_code == 202
    return res.json()["jobId"]


def make_worker(db_path: str) -> JobWorker:
    init_db(db_path)
    return JobWorker(
        JobRepository(db_path),
        registry_with(lambda ctx, payload: {}),
        1,
        shutdown_timeout=1,
        store_retry_attempts=1,
        store_retry_delay=0,
        pending_retry_interval=1,
    )


# --- 정상 종료 ---


def test_shutdown_waits_for_running_job_to_finish(db_path):
    release = threading.Event()

    def slow(ctx, payload):
        release.wait(5)
        return {"done": True}

    app = create_app(make_settings(db_path, shutdown_timeout_seconds=5), registry_with(slow))
    client = TestClient(app)
    client.__enter__()
    job_id = start_analysis(client)
    wait_for(client, job_id, {"RUNNING"})

    worker = app.state.worker

    def release_when_stopping():
        wait_until(lambda: not worker.is_accepting)
        release.set()

    releaser = threading.Thread(target=release_when_stopping)
    releaser.start()
    client.__exit__(None, None, None)
    releaser.join(5)

    job = JobRepository(db_path).get(job_id)
    assert job.status == JobStatus.SUCCEEDED
    assert job.result_json == '{"done": true}'


def test_shutdown_timeout_marks_running_job_failed(db_path):
    release = threading.Event()
    repo = JobRepository(db_path)

    def stuck(ctx, payload):
        release.wait(10)
        return {}

    app = create_app(make_settings(db_path, shutdown_timeout_seconds=0.1), registry_with(stuck))
    client = TestClient(app)
    client.__enter__()
    job_id = start_analysis(client)
    wait_for(client, job_id, {"RUNNING"})

    # 실행 스레드는 취소로 멈추지 않는다. FAILED가 기록된 뒤 풀어 프로세스 종료를 막지 않게 한다
    def release_when_failed():
        wait_until(lambda: repo.get(job_id).status == JobStatus.FAILED)
        release.set()

    releaser = threading.Thread(target=release_when_failed)
    releaser.start()
    client.__exit__(None, None, None)
    releaser.join(5)

    job = repo.get(job_id)
    assert job.status == JobStatus.FAILED
    assert job.error_message == "서버 종료로 작업이 중단되었습니다."


def test_submit_is_rejected_after_stop(db_path):
    worker = make_worker(db_path)
    service = JobService(JobRepository(db_path), worker)

    async def scenario():
        worker.start()
        await worker.stop()
        with pytest.raises(WorkerUnavailableError):
            worker.submit(QueuedJob(JobType.ANALYSIS, JobContext("x", date(2026, 1, 1), frozenset({"v"})), {}))
        with pytest.raises(WorkerUnavailableError):
            service.create_job(JobType.ANALYSIS, {})

    asyncio.run(scenario())



def test_existing_job_is_returned_even_while_shutting_down(db_path):
    """같은 실행 번호로 다시 오면 종료 중이어도 처음 jobId를 돌려주고, 새 실행 번호는 거절한다(C8)."""
    worker = make_worker(db_path)
    service = JobService(JobRepository(db_path), worker)

    async def scenario():
        worker.start()
        first = service.create_job(JobType.ANALYSIS, {}, idempotency_key="run-1")
        await worker.stop()
        assert service.create_job(JobType.ANALYSIS, {}, idempotency_key="run-1") == first
        with pytest.raises(WorkerUnavailableError):
            service.create_job(JobType.ANALYSIS, {}, idempotency_key="run-2")

    asyncio.run(scenario())

def test_submit_from_another_thread_reaches_worker(db_path):
    worker = make_worker(db_path)
    service = JobService(JobRepository(db_path), worker)
    repo = JobRepository(db_path)

    async def scenario():
        worker.start()
        # 워커가 빈 큐에서 기다리는 상태가 되도록 루프를 몇 번 돌린다(시간이 아니라 스케줄 순서로 보장)
        for _ in range(5):
            await asyncio.sleep(0)
        # 동기 핸들러처럼 다른 스레드에서 제출한다
        job_id = await asyncio.to_thread(service.create_job, JobType.ANALYSIS, {})
        for _ in range(200):
            if repo.get(job_id).status == JobStatus.SUCCEEDED:
                break
            await asyncio.sleep(0.01)
        await worker.stop()
        return job_id

    loop = asyncio.new_event_loop()
    loop.set_debug(True)  # 스레드 안전하지 않은 호출을 잡아낸다
    try:
        job_id = loop.run_until_complete(scenario())
    finally:
        loop.close()
    assert repo.get(job_id).status == JobStatus.SUCCEEDED


# --- 실행 시간 상한 (#332) ---


def test_time_limits_default_to_ten_minutes(db_path):
    settings = make_settings(db_path)
    assert settings.analysis_timeout_seconds == settings.prediction_timeout_seconds == 600


def test_data_sync_time_limit_defaults_to_four_hours_and_is_wired(db_path):
    """데이터 적재도 상한을 둔다(#874). 서버를 만들 때 작업 종류별 상한에 들어가야 실제로 걸린다."""
    settings = make_settings(db_path)
    assert settings.data_sync_timeout_seconds == 14400
    app = create_app(make_settings(db_path, data_sync_timeout_seconds=7200))
    with TestClient(app):
        assert app.state.worker._time_limits[JobType.DATA_SYNC] == 7200


@pytest.mark.parametrize("path, body, setting", [
    ("analysis", ANALYSIS_BODY, "analysis_timeout_seconds"),
    ("prediction", PREDICTION_BODY, "prediction_timeout_seconds"),
])
@pytest.mark.parametrize("late_error", [False, True])
def test_time_limit_fails_the_job_and_discards_the_late_outcome(db_path, path, body, setting, late_error):
    """상한을 넘기면 바로 FAILED다. 늦은 결과·예외는 버리고, 실행 자리는 파이프라인이 끝난 뒤에 비운다."""
    release = threading.Event()
    calls = []

    def pipeline(ctx, payload):
        calls.append(ctx.job_id)
        if len(calls) == 1:
            release.wait(5)
            if late_error:
                raise RuntimeError("late")
        return {"call": len(calls)}

    app = create_app(make_settings(db_path, max_concurrent_jobs=1, **{setting: 0.2}), registry_with(pipeline))
    with TestClient(app) as client:
        try:
            first = client.post(f"{JOBS}/{path}", json=body, headers=HEADERS).json()["jobId"]
            failed = wait_for(client, first, {"FAILED"})
            assert failed["errorMessage"] == "작업 시간이 초과되었습니다. 다시 시도해 주세요."

            run_id = "analysisRunId" if path == "analysis" else "predictionRunId"
            second = client.post(f"{JOBS}/{path}", json={**body, run_id: "next"}, headers=HEADERS).json()["jobId"]
            time.sleep(0.1)
            assert calls == [first]  # 멈춘 실행이 자리를 잡고 있어 다음 작업은 시작하지 않는다
        finally:
            release.set()
        assert wait_for(client, second, {"SUCCEEDED"})["result"] == {"call": 2}
        assert client.get(f"{JOBS}/{first}", headers=HEADERS).json()["status"] == "FAILED"


def test_stuck_pipelines_do_not_block_saving_the_timeout(db_path):
    """파이프라인이 자리를 모두 차지해도 시간 초과 실패는 바로 저장된다(상태 저장은 다른 스레드 풀)."""
    release = threading.Event()
    init_db(db_path)
    repo = JobRepository(db_path)

    async def scenario():
        asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(max_workers=1))
        worker = JobWorker(repo, registry_with(lambda ctx, payload: release.wait(5) and {}), 1, shutdown_timeout=1,
                           store_retry_attempts=1, store_retry_delay=0, pending_retry_interval=1,
                           time_limits={JobType.ANALYSIS: 0.05})
        worker.start()
        job_id = JobService(repo, worker).create_job(JobType.ANALYSIS, {})
        try:
            for _ in range(100):
                if repo.get(job_id).status == JobStatus.FAILED:
                    break
                await asyncio.sleep(0.01)
            return repo.get(job_id).status
        finally:
            release.set()
            await worker.stop()

    assert asyncio.run(scenario()) == JobStatus.FAILED


def test_data_sync_has_no_time_limit(db_path):
    """적재는 수십 분 걸릴 수 있어 분석·질문 생성 상한을 쓰지 않는다."""
    def slow(ctx, payload):
        time.sleep(0.2)
        return {"ok": True}

    settings = make_settings(db_path, analysis_timeout_seconds=0.01, prediction_timeout_seconds=0.01)
    with TestClient(create_app(settings, registry_with(slow))) as client:
        job_id = client.post(f"{JOBS}/data-sync", headers=HEADERS, json={
            "dataSyncRunId": "7", "corpCodes": ["00159023"], "start": "2021-01-01", "end": "2026-11-27"}).json()["jobId"]
        assert wait_for(client, job_id, {"SUCCEEDED", "FAILED"})["status"] == "SUCCEEDED"


# --- 저장소 오류 ---


def _flaky(original, fail_times: int, counter: dict):
    def wrapper(self, *args):
        counter["calls"] += 1
        if counter["calls"] <= fail_times:
            raise sqlite3.OperationalError("database is locked")
        return original(self, *args)

    return wrapper


@pytest.mark.parametrize("fail_times", [1, 4])  # 1: 즉시 재시도로 복구, 4: 백그라운드 재시도로 복구
def test_final_save_failure_is_retried_without_rerunning_pipeline(make_client, monkeypatch, fail_times):
    pipeline_calls = {"n": 0}
    save_calls = {"calls": 0}
    monkeypatch.setattr(
        JobRepository, "mark_succeeded", _flaky(JobRepository.mark_succeeded, fail_times, save_calls)
    )

    def counted(ctx, payload):
        pipeline_calls["n"] += 1
        return {"v": 1}

    client = make_client(counted)
    job_id = start_analysis(client)
    done = wait_for(client, job_id, {"SUCCEEDED"})
    assert done["result"] == {"v": 1}
    assert pipeline_calls["n"] == 1
    assert save_calls["calls"] == fail_times + 1


def test_start_save_failure_fails_job_without_running_pipeline(make_client, monkeypatch):
    def always_fail(self, job_id):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(JobRepository, "mark_running", always_fail)
    ran = {"n": 0}

    def pipeline(ctx, payload):
        ran["n"] += 1
        return {}

    client = make_client(pipeline)
    job_id = start_analysis(client)
    done = wait_for(client, job_id, {"FAILED"})
    assert done["errorMessage"] == "작업을 시작하지 못했습니다."
    assert ran["n"] == 0


def test_safe_message_masks_api_keys():
    """실패 문구에 API 키 모양이 섞여도 저장·상태 이벤트로 나가지 않는다(#986)."""
    from job_shell.jobs.worker import _safe_message

    got = _safe_message("LLM 호출 실패: Incorrect API key sk-proj-abcDEF123 / sk-ant-api03-XYZ_-9")
    assert "abcDEF123" not in got and "XYZ_-9" not in got
    assert got == "LLM 호출 실패: Incorrect API key sk-*** / sk-***"
    assert _safe_message("검토 결과를 만들지 못했습니다.") == "검토 결과를 만들지 못했습니다."
    assert _safe_message("  ") != ""
