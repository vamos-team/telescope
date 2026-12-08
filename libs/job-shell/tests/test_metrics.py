from fastapi.testclient import TestClient

from job_shell.main import create_app
from conftest import make_settings


def _client(tmp_path) -> TestClient:
    return TestClient(create_app(make_settings(str(tmp_path / "jobs.db"))))


def test_metrics는_요청_수와_지연과_프로세스_지표를_내보낸다(tmp_path):
    with _client(tmp_path) as client:
        assert client.get("/health").status_code == 200
        body = client.get("/metrics").text

    assert 'http_server_requests_total{method="GET",route="/health",status="200"}' in body
    assert "http_server_request_duration_seconds_bucket" in body
    assert "python_info" in body


def test_metrics_자신의_요청은_세지_않는다(tmp_path):
    with _client(tmp_path) as client:
        client.get("/metrics")
        body = client.get("/metrics").text

    assert 'route="/metrics"' not in body


# ---- 작업 지표(#295) ----
# 지표는 프로세스 전체에 하나라 다른 테스트의 값이 남아 있다. 그래서 전후 차이로 본다.

import threading
import time

from prometheus_client import REGISTRY

from conftest import ANALYSIS_BODY, HEADERS, wait_for
from job_shell.jobs.pipeline import PipelineError
from test_card_plan_job import BODY as CARD_PLAN_BODY

JOBS = "/internal/v1/jobs"


def _value(name: str, **labels) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


def test_작업_대기와_실행_중_수는_자리별로_오르내리고_끝나면_돌아온다(make_client):
    release = threading.Event()

    def pipeline(ctx, payload):
        release.wait(5)
        return {"cards": [], "links": []} if "prompt" in payload else {"ok": True}

    client = make_client(pipeline, max_concurrent_jobs=1, card_plan_concurrent_jobs=1)
    shared_running = _value("job_running", lane="shared", job_type="analysis")
    shared_queued = _value("job_queue_depth", lane="shared", job_type="analysis")
    dedicated_running = _value("job_running", lane="dedicated", job_type="card-plan")
    try:
        first = client.post(f"{JOBS}/analysis", json=ANALYSIS_BODY, headers=HEADERS).json()["jobId"]
        wait_for(client, first, {"RUNNING"})
        second = client.post(f"{JOBS}/analysis", json=ANALYSIS_BODY | {"analysisRunId": "run-2"},
                             headers=HEADERS).json()["jobId"]
        plan = client.post(f"{JOBS}/card-plan", json=CARD_PLAN_BODY, headers=HEADERS).json()["jobId"]
        wait_for(client, plan, {"RUNNING"})

        assert _value("job_running", lane="shared", job_type="analysis") == shared_running + 1
        assert _value("job_queue_depth", lane="shared", job_type="analysis") == shared_queued + 1
        assert _value("job_running", lane="dedicated", job_type="card-plan") == dedicated_running + 1
    finally:
        release.set()
    for job_id in (first, second, plan):
        wait_for(client, job_id, {"SUCCEEDED"})

    assert _value("job_running", lane="shared", job_type="analysis") == shared_running
    assert _value("job_queue_depth", lane="shared", job_type="analysis") == shared_queued
    assert _value("job_running", lane="dedicated", job_type="card-plan") == dedicated_running


def test_기다린_시간과_실행_시간을_결과별로_남긴다(make_client):
    def pipeline(ctx, payload):
        if payload.get("analysis_run_id") == "fail":
            raise PipelineError("근거가 부족합니다.")
        return {"ok": True}

    client = make_client(pipeline)
    waits = _value("job_wait_seconds_count", job_type="analysis")
    ok = _value("job_run_seconds_count", job_type="analysis", outcome="succeeded")
    failed = _value("job_run_seconds_count", job_type="analysis", outcome="failed")

    done = client.post(f"{JOBS}/analysis", json=ANALYSIS_BODY | {"analysisRunId": "ok"}, headers=HEADERS).json()["jobId"]
    bad = client.post(f"{JOBS}/analysis", json=ANALYSIS_BODY | {"analysisRunId": "fail"}, headers=HEADERS).json()["jobId"]
    wait_for(client, done, {"SUCCEEDED"})
    wait_for(client, bad, {"FAILED"})

    assert _value("job_wait_seconds_count", job_type="analysis") == waits + 2
    assert _value("job_run_seconds_count", job_type="analysis", outcome="succeeded") == ok + 1
    assert _value("job_run_seconds_count", job_type="analysis", outcome="failed") == failed + 1


def test_시간_초과는_실행_시간과_자리를_더_붙잡은_시간을_따로_남긴다(make_client):
    release = threading.Event()

    def stuck(ctx, payload):
        release.wait(5)
        return {"ok": True}

    client = make_client(stuck, analysis_timeout_seconds=0.05)
    timeouts = _value("job_run_seconds_count", job_type="analysis", outcome="timeout")
    held = _value("job_slot_held_after_timeout_seconds_count", job_type="analysis")

    job_id = client.post(f"{JOBS}/analysis", json=ANALYSIS_BODY, headers=HEADERS).json()["jobId"]
    wait_for(client, job_id, {"FAILED"})
    assert _value("job_run_seconds_count", job_type="analysis", outcome="timeout") == timeouts + 1
    # 파이프라인이 아직 자리를 붙잡고 있어 자리 점유 시간은 아직 없다
    assert _value("job_slot_held_after_timeout_seconds_count", job_type="analysis") == held

    release.set()
    deadline = time.monotonic() + 5
    while _value("job_slot_held_after_timeout_seconds_count", job_type="analysis") == held:
        assert time.monotonic() < deadline, "자리를 비운 뒤에도 자리 점유 시간이 남지 않았다"
        time.sleep(0.01)


def test_metrics_경로에_작업_지표가_나온다(make_client):
    client = make_client(lambda ctx, payload: {"ok": True})
    job_id = client.post(f"{JOBS}/analysis", json=ANALYSIS_BODY, headers=HEADERS).json()["jobId"]
    wait_for(client, job_id, {"SUCCEEDED"})

    body = client.get("/metrics").text
    for name in ("job_queue_depth", "job_running", "job_wait_seconds_bucket", "job_run_seconds_bucket"):
        assert name in body
