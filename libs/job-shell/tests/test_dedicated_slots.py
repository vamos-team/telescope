"""카드 구성(#579)·정리(#630) 전용 실행 자리. 긴 작업이 공용 자리를 모두 차지해도 사용자가 기다리는 카드 구성은 바로 시작한다."""
import threading

from conftest import ANALYSIS_BODY, HEADERS, wait_for
from test_card_plan_job import BODY as CARD_PLAN_BODY
from test_summary_job import BODY as SUMMARY_BODY, OK as SUMMARY_OK

JOBS = "/internal/v1/jobs"
EMPTY_PLAN = {"cards": [], "links": []}


def blocking_pipeline(release: threading.Event):
    """분석은 release까지 붙잡고, 카드 구성은 바로 끝난다."""

    def pipeline(ctx, payload):
        if "prompt" in payload:
            return EMPTY_PLAN
        if "instruction" in payload:
            return SUMMARY_OK
        release.wait(5)
        return {"ok": True}

    return pipeline


def start(client, kind: str, run: str = "") -> str:
    if kind == "card-plan":
        body = CARD_PLAN_BODY | {"cardPlanRunId": run or "12"}
    elif kind == "summary":
        body = SUMMARY_BODY | {"summaryRunId": run or "31"}
    else:
        body = ANALYSIS_BODY | ({"analysisRunId": run} if run else {})
    res = client.post(f"{JOBS}/{kind}", json=body, headers=HEADERS)
    assert res.status_code == 202, res.text
    return res.json()["jobId"]


def test_card_plan_starts_even_when_long_jobs_fill_every_shared_slot(make_client):
    release = threading.Event()
    client = make_client(blocking_pipeline(release), max_concurrent_jobs=1, card_plan_concurrent_jobs=1)
    try:
        analysis = start(client, "analysis")
        wait_for(client, analysis, {"RUNNING"})

        plan = start(client, "card-plan")

        # 공용 자리 1개는 분석이 쥐고 있지만, 카드 구성은 전용 자리에서 바로 끝난다
        assert wait_for(client, plan, {"SUCCEEDED"})["result"] == EMPTY_PLAN
        assert client.get(f"{JOBS}/{analysis}", headers=HEADERS).json()["status"] == "RUNNING"
    finally:
        release.set()
    wait_for(client, analysis, {"SUCCEEDED"})


def test_without_dedicated_slots_card_plan_waits_behind_long_jobs(make_client):
    """0이면 이전처럼 공용 자리를 같이 써서 긴 작업 뒤에 줄을 선다(비교용)."""
    release = threading.Event()
    client = make_client(blocking_pipeline(release), max_concurrent_jobs=1, card_plan_concurrent_jobs=0)
    try:
        analysis = start(client, "analysis")
        wait_for(client, analysis, {"RUNNING"})
        plan = start(client, "card-plan")

        assert client.get(f"{JOBS}/{plan}", headers=HEADERS).json()["status"] == "QUEUED"
    finally:
        release.set()
    wait_for(client, plan, {"SUCCEEDED"})


def test_card_plans_do_not_take_shared_slots_from_long_jobs(make_client):
    """카드 구성이 전용 자리를 모두 써도 분석은 공용 자리에서 바로 시작한다."""
    plan_release = threading.Event()

    def pipeline(ctx, payload):
        if "prompt" in payload:
            plan_release.wait(5)
            return EMPTY_PLAN
        return {"ok": True}

    client = make_client(pipeline, max_concurrent_jobs=1, card_plan_concurrent_jobs=1)
    try:
        first = start(client, "card-plan", "1")
        wait_for(client, first, {"RUNNING"})
        second = start(client, "card-plan", "2")
        analysis = start(client, "analysis")

        assert wait_for(client, analysis, {"SUCCEEDED"})["status"] == "SUCCEEDED"
        # 전용 자리가 1개라 두 번째 카드 구성은 첫 번째 뒤에 줄을 선다(공용 자리로 넘어가지 않는다)
        assert client.get(f"{JOBS}/{second}", headers=HEADERS).json()["status"] == "QUEUED"
    finally:
        plan_release.set()
    wait_for(client, second, {"SUCCEEDED"})


def test_dedicated_slots_default_to_two_for_card_plans_and_summaries():
    from job_shell.config import Settings

    settings = Settings(_env_file=None, internal_api_key="k", db_path="x")
    assert settings.card_plan_concurrent_jobs == 2
    assert settings.summary_concurrent_jobs == 2


def test_summary_starts_even_when_long_jobs_fill_every_shared_slot(make_client):
    release = threading.Event()
    client = make_client(blocking_pipeline(release), max_concurrent_jobs=1, summary_concurrent_jobs=1)
    try:
        analysis = start(client, "analysis")
        wait_for(client, analysis, {"RUNNING"})

        summary = start(client, "summary")

        # 공용 자리 1개는 분석이 쥐고 있지만, 정리는 전용 자리에서 바로 끝난다
        assert wait_for(client, summary, {"SUCCEEDED"})["result"] == SUMMARY_OK
    finally:
        release.set()
    wait_for(client, analysis, {"SUCCEEDED"})


def test_shutdown_fails_a_stuck_card_plan_on_its_dedicated_slot(db_path):
    """종료 대기 시간을 넘긴 전용 자리의 작업도 공용 자리와 같게 FAILED(종료 사유)로 남는다."""
    import asyncio

    from conftest import registry_with
    from job_shell.db import init_db
    from job_shell.jobs.models import JobStatus, JobType
    from job_shell.jobs.repository import JobRepository
    from job_shell.jobs.service import JobService
    from job_shell.jobs.worker import SHUTDOWN_ERROR_MESSAGE, JobWorker

    release = threading.Event()
    init_db(db_path)
    repo = JobRepository(db_path)

    async def scenario():
        worker = JobWorker(repo, registry_with(lambda ctx, payload: release.wait(5) and {}), 1, shutdown_timeout=0.1,
                           store_retry_attempts=1, store_retry_delay=0, pending_retry_interval=1,
                           dedicated={JobType.CARD_PLAN: 1})
        worker.start()
        job_id = JobService(repo, worker).create_job(JobType.CARD_PLAN, {})
        for _ in range(100):
            if repo.get(job_id).status == JobStatus.RUNNING:
                break
            await asyncio.sleep(0.01)
        try:
            await worker.stop()
        finally:
            release.set()
        return repo.get(job_id)

    job = asyncio.run(scenario())
    assert job.status == JobStatus.FAILED and job.error_message == SHUTDOWN_ERROR_MESSAGE
