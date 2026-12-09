"""둘러보기 연간 애널리스트 Agent(ANALYST_INSIGHT) 작업(#669): 요청 검증, JobContext 고정, 멱등, 결과 모양 확인, 가짜 결과.
계약: docs/backend/ai-contract.md 2.20."""

from datetime import date

import pytest

from conftest import HEADERS, wait_for
from job_shell.jobs.fake_analysis import FAKE_NOTICE, fake_analyst_insight_result
from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import JobContext
from job_shell.jobs.results import check_result

JOBS = "/internal/v1/jobs"
BODY = {
    "analystInsightRunId": "5",
    "asOfDate": "2025-12-31",
    "company": "KT",
    "year": 2025,
    "dataVersion": {"id": 3, "duckdbPath": "duckdb/finance-7.duckdb", "embed": "m@c"},
    "allowedDocuments": [
        {"documentId": "17", "documentVersionId": "41", "role": "EVIDENCE", "company": "KT",
         "publishedDate": "2025-11-10", "docVersion": "ir:kt@1"},
    ],
}
OK = {"schemaVersion": 1, "opinion": {"label": "BUY"}, "targetDirection": {"label": "KEEP"}, "summary": {"body": "본문"}}


def test_analyst_insight_route_fixes_the_scope_in_the_context(make_client):
    seen = {}

    def pipeline(ctx, payload):
        seen.update(ctx=ctx, payload=payload)
        return OK

    client = make_client(pipeline)
    res = client.post(f"{JOBS}/analyst-insight", json=BODY, headers=HEADERS)

    assert res.status_code == 202
    assert wait_for(client, res.json()["jobId"], {"SUCCEEDED", "FAILED"})["status"] == "SUCCEEDED"
    assert seen["ctx"].as_of_date == date(2025, 12, 31)
    assert seen["ctx"].allowed_document_version_ids == frozenset({"41"})
    assert seen["ctx"].data_version.id == 3
    assert "as_of_date" not in seen["payload"]
    assert seen["payload"]["company"] == "KT" and seen["payload"]["year"] == 2025
    assert "canvas" not in seen["payload"]


def test_same_analyst_insight_run_returns_the_same_job(make_client):
    client = make_client(lambda ctx, payload: OK)

    first = client.post(f"{JOBS}/analyst-insight", json=BODY, headers=HEADERS).json()["jobId"]
    again = client.post(f"{JOBS}/analyst-insight", json=BODY, headers=HEADERS).json()["jobId"]

    assert first == again
    wait_for(client, first, {"SUCCEEDED"})


@pytest.mark.parametrize("change", [
    {"company": "SKB"},
    {"dataVersion": None},
    {"year": 1999},
    {"asOfDate": "2025-09-30"},                               # 기준 시점은 그해 12월 31일
    {"allowedDocuments": [{"documentId": "17", "documentVersionId": "41", "role": "EVIDENCE",
                           "publishedDate": "2026-01-05"}]},  # 기준 시점 뒤 문서
    {"analystInsightRunId": ""},
])
def test_invalid_analyst_insight_requests_are_rejected(make_client, change):
    client = make_client(lambda ctx, payload: OK)
    assert client.post(f"{JOBS}/analyst-insight", json={**BODY, **change}, headers=HEADERS).status_code == 422


@pytest.mark.parametrize("result, ok", [
    (OK, True),
    ({"schemaVersion": 1, "opinion": {}, "targetDirection": {}}, False),
    ({"schemaVersion": 2, "opinion": {}, "targetDirection": {}, "summary": {}}, False),
])
def test_analyst_insight_result_shape_is_checked(result, ok):
    assert (check_result(JobType.ANALYST_INSIGHT, result) is None) is ok


def test_fake_analyst_insight_cites_the_first_allowed_document():
    ctx = JobContext(job_id="j1", as_of_date=date(2025, 12, 31), allowed_document_version_ids=frozenset({"41"}))
    payload = {"company": "KT", "year": 2025, "allowed_documents": [
        {"document_id": "17", "document_version_id": "41", "published_date": "2025-11-10"}]}

    result = fake_analyst_insight_result(ctx, payload)

    assert check_result(JobType.ANALYST_INSIGHT, result) is None
    assert result["company"] == "KT" and result["year"] == 2025
    assert result["summary"]["cites"] == [{"cite": "[doc:41]", "publishedDate": "2025-11-10"}]
    assert result["evidenceTables"] == [] and FAKE_NOTICE in result["meta"]["warnings"]
    assert fake_analyst_insight_result(ctx, {"company": "KT", "year": 2025})["summary"]["body"] == FAKE_NOTICE
