"""작업마다 쓰는 LLM 설정(#988): 요청의 `llm` 칸 → payload·contextvar, 결과의 `llm` 칸, 키 조회, 연결 확인 경로."""
import sys
import types

import httpx
import pytest

from conftest import ANALYSIS_BODY, HEADERS, wait_for
from job_shell import llm as job_llm

JOBS = "/internal/v1/jobs"
LLM = {"settingVersion": 7, "provider": "anthropic", "model": "claude-x"}


def test_llm_setting_reaches_the_pipeline_thread_and_the_result(make_client):
    seen = {}

    def pipeline(ctx, payload):
        job = job_llm.current()
        seen["job"] = job
        seen["payload_llm"] = payload.get("llm")
        job_llm.note_used(job.provider, job.model)
        job_llm.note_used(job.provider, job.model)   # 같은 모델은 한 번만 남는다
        return {"schemaVersion": 1, "review": {}}

    client = make_client(pipeline)
    job_id = client.post(f"{JOBS}/analysis", json={**ANALYSIS_BODY, "llm": LLM}, headers=HEADERS).json()["jobId"]
    body = wait_for(client, job_id, {"SUCCEEDED", "FAILED"})

    assert body["status"] == "SUCCEEDED"
    assert seen["job"] == job_llm.JobLlm(setting_version=7, provider="anthropic", model="claude-x")
    assert seen["payload_llm"] == {"setting_version": 7, "provider": "anthropic", "model": "claude-x"}
    assert body["result"]["llm"] == {"settingVersion": 7, "used": [{"provider": "anthropic", "model": "claude-x"}]}
    assert job_llm.current() is None   # 작업이 끝나면 비운다


def test_without_llm_setting_payload_is_unchanged_and_env_use_is_recorded(make_client):
    seen = {}

    def pipeline(ctx, payload):
        seen["job"] = job_llm.current()
        seen["has_llm"] = "llm" in payload
        job_llm.note_used("openai", "gpt-env")
        return {"schemaVersion": 1, "review": {}}

    client = make_client(pipeline)
    job_id = client.post(f"{JOBS}/analysis", json=ANALYSIS_BODY, headers=HEADERS).json()["jobId"]
    body = wait_for(client, job_id, {"SUCCEEDED", "FAILED"})

    assert seen == {"job": None, "has_llm": False}
    assert body["result"]["llm"] == {"settingVersion": None, "used": [{"provider": "openai", "model": "gpt-env"}]}


@pytest.mark.parametrize("bad", [{**LLM, "provider": "gemini"}, {**LLM, "settingVersion": 0}, {**LLM, "model": "bad model!"}])
def test_bad_llm_setting_is_rejected(make_client, bad):
    client = make_client(lambda ctx, payload: {})
    assert client.post(f"{JOBS}/analysis", json={**ANALYSIS_BODY, "llm": bad}, headers=HEADERS).status_code == 422


def test_key_error_fails_the_job_with_a_user_message(make_client):
    def pipeline(ctx, payload):
        raise job_llm.LlmKeyError(job_llm.KEY_NOT_FOUND_MESSAGE)

    client = make_client(pipeline)
    job_id = client.post(f"{JOBS}/analysis", json={**ANALYSIS_BODY, "llm": LLM}, headers=HEADERS).json()["jobId"]
    body = wait_for(client, job_id, {"SUCCEEDED", "FAILED"})
    assert body["status"] == "FAILED" and body["errorMessage"] == job_llm.KEY_NOT_FOUND_MESSAGE


def _missing_key_client():
    return _key_client(lambda request: httpx.Response(404, json={}))


def _rewrap_as_pipeline_message():
    from job_shell.jobs.pipeline import PipelineError
    raise PipelineError("관련 카드를 찾지 못했습니다.")


def _rewrap_as_unexpected_error():
    raise RuntimeError("boom")


@pytest.mark.parametrize("rewrap", [_rewrap_as_pipeline_message, _rewrap_as_unexpected_error])
def test_config_error_message_wins_over_the_pipeline_message(make_client, rewrap):
    """파이프라인이 키 오류를 잡아 자기 문구(또는 다른 예외)로 바꿔도, 작업 실패 문구는 설정 오류 문구다(#1028)."""
    def pipeline(ctx, payload):
        try:
            job_llm.current().api_key()
        except job_llm.LlmKeyError:
            rewrap()

    job_llm.set_key_client(_missing_key_client())
    try:
        client = make_client(pipeline)
        job_id = client.post(f"{JOBS}/analysis", json={**ANALYSIS_BODY, "llm": LLM}, headers=HEADERS).json()["jobId"]
        body = wait_for(client, job_id, {"SUCCEEDED", "FAILED"})
    finally:
        job_llm.set_key_client(None)
    assert body["status"] == "FAILED" and body["errorMessage"] == job_llm.KEY_NOT_FOUND_MESSAGE


def test_pipeline_message_is_kept_without_config_error(make_client):
    from job_shell.jobs.pipeline import PipelineError

    def pipeline(ctx, payload):
        raise PipelineError("관련 카드를 찾지 못했습니다.")

    client = make_client(pipeline)
    job_id = client.post(f"{JOBS}/analysis", json={**ANALYSIS_BODY, "llm": LLM}, headers=HEADERS).json()["jobId"]
    body = wait_for(client, job_id, {"SUCCEEDED", "FAILED"})
    assert body["errorMessage"] == "관련 카드를 찾지 못했습니다."


def test_config_error_does_not_fail_a_job_that_succeeds(make_client):
    def pipeline(ctx, payload):
        job_llm.report_config_error(job_llm.KEY_UNAVAILABLE_MESSAGE)   # 선택 기능만 실패하고 작업은 끝난 경우
        return {"schemaVersion": 1, "review": {}}

    client = make_client(pipeline)
    job_id = client.post(f"{JOBS}/analysis", json=ANALYSIS_BODY, headers=HEADERS).json()["jobId"]
    assert wait_for(client, job_id, {"SUCCEEDED", "FAILED"})["status"] == "SUCCEEDED"


# ─── 키 조회 ─────────────────────────────────────────────────


def _key_client(handler, **kw):
    return job_llm.KeyClient("http://research:8080", "internal", transport=httpx.MockTransport(handler), **kw)


def test_key_client_fetches_once_and_caches():
    calls = []

    def handler(request):
        calls.append((request.url.path, request.headers.get("X-Internal-Api-Key")))
        return httpx.Response(200, json={"data": {"provider": "anthropic", "apiKey": "sk-ant-abc"}, "error": None})

    client = _key_client(handler)
    assert client.get(3) == "sk-ant-abc" and client.get(3) == "sk-ant-abc"
    assert calls == [("/internal/v1/ai-settings/3/key", "internal")]


@pytest.mark.parametrize(("status", "message"), [(404, job_llm.KEY_NOT_FOUND_MESSAGE), (500, job_llm.KEY_UNAVAILABLE_MESSAGE)])
def test_key_client_errors_become_job_failures(status, message):
    client = _key_client(lambda request: httpx.Response(status, json={}))
    with pytest.raises(job_llm.LlmKeyError) as e:
        client.get(3)
    assert e.value.user_message == message


def test_key_client_without_research_address_fails():
    with pytest.raises(job_llm.LlmKeyError):
        job_llm.KeyClient(None, "internal").get(3)


def test_key_client_refetches_after_ttl():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(200, json={"data": {"apiKey": "sk-ant-abc"}})

    client = _key_client(handler, ttl=0.0)
    client.get(3)
    client.get(3)
    assert len(calls) == 2   # 폐기를 늦게 알지 않게 오래 들고 있지 않는다


# ─── 연결 확인 경로 ─────────────────────────────────────────


def test_connection_check_is_501_without_the_agent_provider_module(make_client, monkeypatch):
    monkeypatch.setitem(sys.modules, "llm_provider", None)   # import가 ImportError를 낸다(ingestion-worker)
    client = make_client(lambda ctx, payload: {})
    body = {"provider": "anthropic", "model": "claude-x", "apiKey": "sk-ant-abc"}
    assert client.post("/internal/v1/llm/test", json=body, headers=HEADERS).status_code == 501
    assert client.post("/internal/v1/llm/test", json=body).status_code == 401


def test_connection_check_calls_the_provider_module(make_client, monkeypatch):
    seen = []
    module = types.SimpleNamespace(test_connection=lambda p, m, k: seen.append((p, m, k)) or (False, "authentication_error: x"))
    monkeypatch.setitem(sys.modules, "llm_provider", module)
    client = make_client(lambda ctx, payload: {})

    resp = client.post("/internal/v1/llm/test", json={"provider": "anthropic", "model": "claude-x", "apiKey": "sk-ant-abc"},
                       headers=HEADERS)
    assert resp.status_code == 200 and resp.json() == {"ok": False, "message": "authentication_error: x"}
    assert seen == [("anthropic", "claude-x", "sk-ant-abc")]
    bad = client.post("/internal/v1/llm/test", json={"provider": "gemini", "model": "m", "apiKey": "k"}, headers=HEADERS)
    assert bad.status_code == 422


# ─── Kafka로 들어온 요청 ──────────────────────────────────────


def test_kafka_request_carries_the_llm_setting_to_the_payload():
    from job_shell.jobs.models import JobType
    from job_shell.kafka.envelope import Envelope
    from job_shell.kafka.requests import parse
    from job_shell.kafka.topics import REQUEST_EVENT_TYPE, REQUEST_EVENT_VERSION

    def envelope(body):
        return Envelope(event_id="e1", event_type=REQUEST_EVENT_TYPE, event_version=REQUEST_EVENT_VERSION,
                        occurred_at="2026-12-16T00:00:00Z", trace_id=None, payload=body)

    with_llm = parse(JobType.ANALYSIS, 11, envelope({**ANALYSIS_BODY, "llm": LLM}))
    assert job_llm.from_payload(with_llm.payload) == job_llm.JobLlm(7, "anthropic", "claude-x")
    without = parse(JobType.ANALYSIS, 12, envelope(ANALYSIS_BODY))
    assert "llm" not in without.payload and job_llm.from_payload(without.payload) is None
