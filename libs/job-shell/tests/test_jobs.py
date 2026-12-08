import dataclasses
import threading
import time
from datetime import date

import pytest

from conftest import ANALYSIS_BODY, HEADERS, PREDICTION_BODY, wait_for, wait_until
from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import JobContext, PipelineError
from job_shell.jobs.repository import JobRepository
from job_shell.db import init_db

JOBS = "/internal/v1/jobs"


def ok(ctx, payload):
    return {"ok": True}


def test_health_does_not_require_auth(make_client):
    client = make_client(ok)
    assert client.get("/health").json() == {"status": "ok"}


@pytest.mark.parametrize("headers", [{}, {"X-Internal-Api-Key": "wrong"}])
def test_rejects_missing_or_wrong_api_key(make_client, headers):
    client = make_client(ok)
    assert client.post(f"{JOBS}/analysis", json=ANALYSIS_BODY, headers=headers).status_code == 401
    assert client.get(f"{JOBS}/anything", headers=headers).status_code == 401


def test_start_returns_job_id_immediately_and_transitions_to_succeeded(make_client):
    release = threading.Event()

    def slow(ctx, payload):
        release.wait(5)
        return {"answer": 42}

    client = make_client(slow)
    started = time.monotonic()
    res = client.post(f"{JOBS}/analysis", json=ANALYSIS_BODY, headers=HEADERS)
    assert time.monotonic() - started < 1
    assert res.status_code == 202
    job_id = res.json()["jobId"]

    running = wait_for(client, job_id, {"RUNNING"})
    assert running["result"] is None and running["errorMessage"] is None
    assert running["startedAt"] is not None and running["finishedAt"] is None

    release.set()
    done = wait_for(client, job_id, {"SUCCEEDED"})
    times = {k: done.pop(k) for k in ("startedAt", "finishedAt")}
    assert done == {"jobId": job_id, "status": "SUCCEEDED", "result": {"answer": 42}, "errorMessage": None}
    assert times["startedAt"] == running["startedAt"]
    done |= times
    # 종료 후에도 같은 결과를 반복 조회할 수 있다
    assert client.get(f"{JOBS}/{job_id}", headers=HEADERS).json() == done


def test_status_reports_actual_start_and_finish_times_in_utc(make_client):
    """backend가 조회 시각이 아니라 실제 시각을 남기도록 시작·종료 시각을 시간대와 함께 준다(#580)."""
    from datetime import datetime, timedelta, timezone

    release = threading.Event()

    def slow(ctx, payload):
        release.wait(5)
        return {"ok": True}

    client = make_client(slow)
    before = datetime.now(timezone.utc)
    job_id = client.post(f"{JOBS}/analysis", json=ANALYSIS_BODY, headers=HEADERS).json()["jobId"]
    running = wait_for(client, job_id, {"RUNNING"})
    time.sleep(0.05)
    release.set()
    done = wait_for(client, job_id, {"SUCCEEDED"})
    time.sleep(0.2)  # 조회를 늦게 해도 종료 시각은 그대로다
    again = client.get(f"{JOBS}/{job_id}", headers=HEADERS).json()

    started = datetime.fromisoformat(running["startedAt"])
    finished = datetime.fromisoformat(done["finishedAt"])
    assert started.utcoffset() == timedelta(0) and finished.utcoffset() == timedelta(0)
    assert before <= started < finished <= datetime.now(timezone.utc)
    assert again["finishedAt"] == done["finishedAt"]


def test_queued_job_has_no_times_yet(make_client):
    """동시 실행 자리가 차 기다리는 작업은 시작 전이라 시각이 없다."""
    release = threading.Event()

    def slow(ctx, payload):
        release.wait(5)
        return {"ok": True}

    client = make_client(slow, max_concurrent_jobs=1)
    first = client.post(f"{JOBS}/analysis", json=ANALYSIS_BODY, headers=HEADERS).json()["jobId"]
    wait_for(client, first, {"RUNNING"})
    second = client.post(f"{JOBS}/prediction", json=PREDICTION_BODY, headers=HEADERS).json()["jobId"]
    queued = client.get(f"{JOBS}/{second}", headers=HEADERS).json()
    release.set()
    assert queued["status"] == "QUEUED"
    assert queued["startedAt"] is None and queued["finishedAt"] is None


def test_unknown_job_is_404(make_client):
    client = make_client(ok)
    res = client.get(f"{JOBS}/does-not-exist", headers=HEADERS)
    assert res.status_code == 404


def test_pipeline_error_message_is_exposed(make_client):
    def fail(ctx, payload):
        raise PipelineError("허용 문서가 없습니다")

    client = make_client(fail)
    job_id = client.post(f"{JOBS}/analysis", json=ANALYSIS_BODY, headers=HEADERS).json()["jobId"]
    done = wait_for(client, job_id, {"FAILED"})
    assert done["errorMessage"] == "허용 문서가 없습니다"
    assert done["result"] is None


def test_unexpected_exception_hides_internal_details(make_client):
    def crash(ctx, payload):
        raise RuntimeError("/secret/path/file.pdf 원문 내용")

    client = make_client(crash)
    job_id = client.post(f"{JOBS}/analysis", json=ANALYSIS_BODY, headers=HEADERS).json()["jobId"]
    done = wait_for(client, job_id, {"FAILED"})
    assert done["errorMessage"] == "작업 처리 중 오류가 발생했습니다."


def test_non_serializable_result_is_failure(make_client):
    client = make_client(lambda ctx, payload: {"bad": object()})
    job_id = client.post(f"{JOBS}/analysis", json=ANALYSIS_BODY, headers=HEADERS).json()["jobId"]
    assert wait_for(client, job_id, {"FAILED"})["errorMessage"] == "작업 처리 중 오류가 발생했습니다."


def test_long_error_message_is_truncated(make_client):
    def fail(ctx, payload):
        raise PipelineError("가" * 600)

    client = make_client(fail)
    job_id = client.post(f"{JOBS}/analysis", json=ANALYSIS_BODY, headers=HEADERS).json()["jobId"]
    assert len(wait_for(client, job_id, {"FAILED"})["errorMessage"]) == 500


def test_concurrency_is_limited(make_client):
    lock = threading.Lock()
    state = {"current": 0, "max": 0}
    release = threading.Event()

    def tracked(ctx, payload):
        with lock:
            state["current"] += 1
            state["max"] = max(state["max"], state["current"])
        release.wait(5)
        with lock:
            state["current"] -= 1
        return {}

    client = make_client(tracked, max_concurrent_jobs=2)
    job_ids = [
        # 실행 번호가 같으면 같은 작업이 되므로(멱등) 번호를 달리한다
        client.post(f"{JOBS}/analysis", json={**ANALYSIS_BODY, "analysisRunId": f"run-{i}"}, headers=HEADERS).json()["jobId"]
        for i in range(3)
    ]
    # 워커 2개가 모두 막혀 있으면 세 번째는 시작될 수 없다
    wait_until(lambda: state["current"] == 2)
    statuses = sorted(client.get(f"{JOBS}/{j}", headers=HEADERS).json()["status"] for j in job_ids)
    assert statuses == ["QUEUED", "RUNNING", "RUNNING"]

    release.set()
    for job_id in job_ids:
        wait_for(client, job_id, {"SUCCEEDED"})
    assert state["max"] == 2


def test_context_is_fixed_and_excluded_from_payload(make_client):
    seen = {}

    def capture(ctx, payload):
        seen["ctx"], seen["payload"] = ctx, payload
        try:
            ctx.as_of_date = date(2099, 1, 1)
        except dataclasses.FrozenInstanceError:
            seen["frozen"] = True
        return {}

    client = make_client(capture)
    job_id = client.post(f"{JOBS}/analysis", json=ANALYSIS_BODY, headers=HEADERS).json()["jobId"]
    wait_for(client, job_id, {"SUCCEEDED"})

    ctx = seen["ctx"]
    assert ctx.job_id == job_id
    assert ctx.as_of_date == date(2026, 6, 30)
    assert ctx.allowed_document_version_ids == frozenset({"v1", "v2"})
    assert seen["frozen"] is True
    assert "asOfDate" not in seen["payload"] and "as_of_date" not in seen["payload"]
    assert "allowed_document_version_ids" not in seen["payload"]
    assert seen["payload"]["analysis_run_id"] == "run-1"


@pytest.mark.parametrize(
    "body",
    [
        {k: v for k, v in ANALYSIS_BODY.items() if k != "asOfDate"},
        {k: v for k, v in ANALYSIS_BODY.items() if k != "canvas"},
        {**ANALYSIS_BODY, "allowedDocuments": [{**ANALYSIS_BODY["allowedDocuments"][0], "documentVersionId": " "}]},
        # 문서 번호 없음(문서 카드와 이을 수 없다)
        {**ANALYSIS_BODY, "allowedDocuments": [{k: v for k, v in ANALYSIS_BODY["allowedDocuments"][0].items() if k != "documentId"}]},
        # 기준 시점 이후 발행 문서(C9)
        {**ANALYSIS_BODY, "allowedDocuments": [{**ANALYSIS_BODY["allowedDocuments"][0], "publishedDate": "2026-07-01"}]},
        # 예산서 둘(C5), 같은 문서 두 번
        {**ANALYSIS_BODY, "allowedDocuments": [{**ANALYSIS_BODY["allowedDocuments"][1], "documentVersionId": "a"},
                                               {**ANALYSIS_BODY["allowedDocuments"][1], "documentVersionId": "b"}]},
        {**ANALYSIS_BODY, "allowedDocuments": [ANALYSIS_BODY["allowedDocuments"][0], ANALYSIS_BODY["allowedDocuments"][0]]},
        {**ANALYSIS_BODY, "allowedDocuments": [{**ANALYSIS_BODY["allowedDocuments"][0], "role": "OTHER"}]},
    ],
)
def test_rejects_missing_scope(make_client, body):
    client = make_client(ok)
    assert client.post(f"{JOBS}/analysis", json=body, headers=HEADERS).status_code == 422


def test_validation_error_does_not_echo_input(make_client):
    client = make_client(ok)
    secret = "문서 본문 일부"
    res = client.post(f"{JOBS}/analysis", json={**ANALYSIS_BODY, "asOfDate": secret}, headers=HEADERS)
    assert res.status_code == 422
    assert secret not in res.text


@pytest.mark.parametrize(
    "path, body",
    [
        ("document-preparation", {"documentId": "d1", "documentVersionId": "v1", "fileStorageKey": "k", "title": "예산서", "publishedDate": "2026-03-02"}),
        ("prediction", PREDICTION_BODY),
    ],
)
def test_other_job_types_start(make_client, path, body):
    client = make_client(ok)
    res = client.post(f"{JOBS}/{path}", json=body, headers=HEADERS)
    assert res.status_code == 202
    wait_for(client, res.json()["jobId"], {"SUCCEEDED"})


def test_restart_fails_unfinished_jobs_and_keeps_finished(db_path, make_client):
    init_db(db_path)
    repo = JobRepository(db_path)
    repo.create("queued", JobType.ANALYSIS)
    repo.create("running", JobType.ANALYSIS)
    repo.mark_running("running")
    repo.create("done", JobType.ANALYSIS)
    repo.mark_succeeded("done", '{"x": 1}')

    client = make_client(ok)  # 서버 기동 = 재시작

    for job_id in ("queued", "running"):
        body = client.get(f"{JOBS}/{job_id}", headers=HEADERS).json()
        assert body["status"] == "FAILED"
        assert body["errorMessage"] == "서버 재시작으로 작업이 중단되었습니다."
    done = client.get(f"{JOBS}/done", headers=HEADERS).json()
    assert done["status"] == "SUCCEEDED" and done["result"] == {"x": 1}


def test_analysis_without_documents_or_data_version_is_accepted(make_client):
    # 공시 표만으로 분석할 수 있고(C5), 적재가 한 번도 성공하지 않았으면 판이 없다(C4)
    client = make_client(ok)
    body = {**ANALYSIS_BODY, "allowedDocuments": [], "dataVersion": None, "userInput": None}
    assert client.post(f"{JOBS}/analysis", json=body, headers=HEADERS).status_code == 202


def test_analysis_payload_keeps_request_fields_and_fixes_scope_in_context(make_client):
    seen = {}
    client = make_client(lambda ctx, payload: seen.update(ctx=ctx, payload=payload) or {})
    job_id = client.post(f"{JOBS}/analysis", json=ANALYSIS_BODY, headers=HEADERS).json()["jobId"]
    wait_for(client, job_id, {"SUCCEEDED"})

    assert seen["ctx"].allowed_document_version_ids == frozenset({"v1", "v2"})
    assert seen["payload"]["canvas"]["last_seq"] == 12
    assert seen["payload"]["data_version"]["duckdb_path"] == "duckdb/finance-7.duckdb"
    assert seen["payload"]["allowed_documents"][1]["role"] == "BUDGET"
    assert seen["payload"]["allowed_documents"][0]["document_id"] == "d1"
    assert seen["payload"]["user_input"] == "설비투자 위주로"



def test_public_document_version_and_embed_reach_the_pipeline(make_client):
    """공용 문서의 내용 버전과 판의 임베딩 모델이 파이프라인 payload까지 그대로 간다(#288)."""
    seen = {}
    client = make_client(lambda ctx, payload: seen.update(payload=payload) or {})
    public = {"documentId": "d9", "documentVersionId": "v9", "role": "EVIDENCE", "company": "SKT",
              "publishedDate": "2026-05-15", "docVersion": "dart:20260515000123@a1b2c3d4e5f6"}
    body = {**ANALYSIS_BODY, "dataVersion": {**ANALYSIS_BODY["dataVersion"], "embed": "m@c1"},
            "allowedDocuments": [*ANALYSIS_BODY["allowedDocuments"], public]}
    job_id = client.post(f"{JOBS}/analysis", json=body, headers=HEADERS).json()["jobId"]
    wait_for(client, job_id, {"SUCCEEDED"})

    assert seen["payload"]["data_version"]["embed"] == "m@c1"
    assert seen["payload"]["allowed_documents"][2]["doc_version"] == "dart:20260515000123@a1b2c3d4e5f6"
    # 업로드 문서는 내용 버전이 없다
    assert seen["payload"]["allowed_documents"][0]["doc_version"] is None


def _public_body(**data_version) -> dict:
    """공용 문서 하나(v9)와 업로드 문서 둘을 허용한 검토 요청."""
    public = {"documentId": "d9", "documentVersionId": "v9", "role": "EVIDENCE", "company": "SKT",
              "publishedDate": "2026-05-15", "docVersion": "dart:20260515000123@a1b2c3d4e5f6"}
    return {**ANALYSIS_BODY, "dataVersion": {**ANALYSIS_BODY["dataVersion"], **data_version},
            "allowedDocuments": [*ANALYSIS_BODY["allowedDocuments"], public]}


@pytest.mark.parametrize("path, body", [
    ("analysis", _public_body(embed="m@c1")),
    ("prediction", {**PREDICTION_BODY, "dataVersion": {"id": 3, "duckdbPath": "duckdb/finance-7.duckdb", "embed": "m@c1"},
                    "allowedDocuments": _public_body()["allowedDocuments"]}),
])
def test_data_version_and_public_document_keys_are_fixed_in_context(make_client, path, body):
    """판·모델·공용 문서 내용 버전을 ctx에 읽기 전용으로 고정한다(#332). 파이프라인이 바꾸지 못한다."""
    seen = {}

    def pipeline(ctx, payload):
        seen["ctx"] = ctx
        try:
            ctx.allowed_document_keys["v9"] = "dart:other@ffff"
        except TypeError:
            seen["keys_frozen"] = True
        try:
            ctx.data_version = None
        except AttributeError:
            seen["frozen"] = True
        return ok(ctx, payload)

    client = make_client(pipeline)
    job_id = client.post(f"{JOBS}/{path}", json=body, headers=HEADERS).json()["jobId"]
    wait_for(client, job_id, {"SUCCEEDED", "FAILED"})

    ctx = seen["ctx"]
    assert ctx.data_version.id == 3
    assert ctx.data_version.duckdb_path == "duckdb/finance-7.duckdb"
    assert ctx.data_version.embed == "m@c1"
    # 업로드 문서(v1, v2)는 키 매핑에 없다
    assert dict(ctx.allowed_document_keys) == {"v9": "dart:20260515000123@a1b2c3d4e5f6"}
    assert seen["keys_frozen"] is True and seen["frozen"] is True


def test_retrieval_scope_headers_follow_the_fixed_context(make_client):
    """ctx에서 retrieval 범위 헤더를 만든다. 값은 retrieval이 읽는 형식(services/retrieval/README.md)이다."""
    seen = {}
    client = make_client(lambda ctx, payload: seen.update(ctx=ctx) or {})
    job_id = client.post(f"{JOBS}/analysis", json=_public_body(embed="m@c1"), headers=HEADERS).json()["jobId"]
    wait_for(client, job_id, {"SUCCEEDED", "FAILED"})

    assert seen["ctx"].retrieval_scope_headers() == {
        "X-Scope-Job-Id": job_id,
        "X-Scope-As-Of-Date": "2026-06-30",
        "X-Scope-Data-Version-Id": "3",
        "X-Scope-Duckdb-Path": "duckdb/finance-7.duckdb",
        "X-Scope-Embed": "m@c1",
        "X-Scope-Allowed-Document-Ids": "v1,v2,v9",
        "X-Scope-Allowed-Document-Keys": "v9=dart:20260515000123@a1b2c3d4e5f6",
    }


def test_retrieval_scope_headers_leave_out_what_the_job_does_not_have():
    """판·공용 문서가 없으면 그 헤더를 빼고, 기준 시점이 없는 작업은 범위를 만들지 않는다."""
    ctx = JobContext(job_id="j1", as_of_date=date(2026, 3, 31), allowed_document_version_ids=frozenset())
    assert ctx.retrieval_scope_headers() == {
        "X-Scope-Job-Id": "j1", "X-Scope-As-Of-Date": "2026-03-31", "X-Scope-Allowed-Document-Ids": ""}
    with pytest.raises(ValueError):
        JobContext(job_id="j2", as_of_date=None, allowed_document_version_ids=None).retrieval_scope_headers()


@pytest.mark.parametrize("body", [
    _public_body(embed=None),
    {**_public_body(), "dataVersion": None},
])
def test_public_documents_without_data_version_or_embed_are_rejected(make_client, body):
    """공용 문서를 허용했는데 판이나 모델이 없으면 retrieval이 찾을 수 없어 시작하지 않는다(422)."""
    client = make_client(ok)

    assert client.post(f"{JOBS}/analysis", json=body, headers=HEADERS).status_code == 422

@pytest.mark.parametrize("path, body, other", [
    ("analysis", ANALYSIS_BODY, {**ANALYSIS_BODY, "analysisRunId": "run-2"}),
    ("prediction", PREDICTION_BODY, {**PREDICTION_BODY, "predictionRunId": "pred-2"}),
    # 자료 준비는 문서 버전이 키다. 다시 올린 파일은 새 버전이라 새로 준비한다(#64)
    ("document-preparation", {"documentId": "d1", "documentVersionId": "v1", "fileStorageKey": "k", "title": "예산서", "publishedDate": "2026-03-02"},
     {"documentId": "d1", "documentVersionId": "v2", "fileStorageKey": "k2", "title": "예산서", "publishedDate": "2026-03-02"}),
])
def test_same_run_returns_the_same_job(make_client, path, body, other):
    client = make_client(ok)
    first = client.post(f"{JOBS}/{path}", json=body, headers=HEADERS).json()["jobId"]
    again = client.post(f"{JOBS}/{path}", json=body, headers=HEADERS).json()["jobId"]
    different = client.post(f"{JOBS}/{path}", json=other, headers=HEADERS).json()["jobId"]

    assert first == again
    assert different != first
