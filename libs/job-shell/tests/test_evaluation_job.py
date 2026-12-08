"""예측 평가(EVALUATION) 작업(#289): 요청 검증, JobContext 고정, 멱등, 결과 모양 확인, 가짜 결과.
계약: docs/ai/agent-evaluation.md 5·6장."""

from datetime import date

import pytest

from conftest import HEADERS, wait_for
from job_shell.jobs.fake_analysis import FAKE_NOTICE, fake_evaluation_result
from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import JobContext
from job_shell.jobs.results import check_result

JOBS = "/internal/v1/jobs"
PREDICTION = {
    "schemaVersion": 1,
    "questions": [{"id": "q1", "q": "감가상각비 증가 폭은?"}, {"id": "q2", "q": "배당 정책은?"}],
    "assumptions": [{"id": "a1", "tag": "da", "period": "2026Q1"}],
    "meta": {"signals": {"missingInputs": []}},
}
BODY = {
    "evaluationRunId": "51",
    "predictionRunId": "41",
    "asOfDate": "2026-08-20",
    "predictionAsOfDate": "2026-03-31",
    "window": {"quarter": "2026Q2", "from": "2026-07-01", "to": "2026-09-30"},
    "dataVersion": {"id": 7, "duckdbPath": "duckdb/finance-7.duckdb", "embed": None},
    "prediction": PREDICTION,
    "review": {"claims": [{"id": "c1", "text": "감가상각비 증가"}]},
}
RESULT = {"schemaVersion": 1, "target": {}, "matches": [], "checks": []}


def test_evaluation_route_fixes_the_as_of_date_and_version_in_the_context(make_client):
    seen = {}

    def pipeline(ctx, payload):
        seen.update(ctx=ctx, payload=payload)
        return RESULT

    client = make_client(pipeline)
    res = client.post(f"{JOBS}/evaluation", json=BODY, headers=HEADERS)

    assert res.status_code == 202
    assert wait_for(client, res.json()["jobId"], {"SUCCEEDED", "FAILED"})["status"] == "SUCCEEDED"
    assert seen["ctx"].as_of_date == date(2026, 8, 20)
    assert seen["ctx"].allowed_document_version_ids == frozenset()  # 평가는 공용 문서 조각을 쓰지 않는다
    assert seen["ctx"].data_version.id == 7
    assert "as_of_date" not in seen["payload"]  # 기준 시점은 JobContext로만 넘긴다
    # agent(evaluation/pipeline.py parse_window)가 읽는 모양
    assert seen["payload"]["window"] == {"quarter": "2026Q2", "start": "2026-07-01", "end": "2026-09-30"}
    assert seen["payload"]["prediction_as_of_date"] == "2026-03-31"
    assert seen["payload"]["prediction"] == PREDICTION
    assert seen["payload"]["review"] == BODY["review"]


def test_same_evaluation_run_returns_the_same_job(make_client):
    client = make_client(lambda ctx, payload: RESULT)

    first = client.post(f"{JOBS}/evaluation", json=BODY, headers=HEADERS).json()["jobId"]
    again = client.post(f"{JOBS}/evaluation", json=BODY, headers=HEADERS).json()["jobId"]
    other = client.post(f"{JOBS}/evaluation", json={**BODY, "evaluationRunId": "52"}, headers=HEADERS).json()["jobId"]

    assert first == again != other
    wait_for(client, first, {"SUCCEEDED"})
    wait_for(client, other, {"SUCCEEDED"})


def window(**change):
    return {"window": {**BODY["window"], **change}}


@pytest.mark.parametrize("change", [
    {"evaluationRunId": ""},
    {"asOfDate": None},                                       # 평가 기준 시점은 필수
    {"predictionAsOfDate": None},
    {"prediction": None},
    {"review": None},
    window(quarter="2Q26"),                                   # 분기 형식
    window(**{"from": "2026-03-31"}),                         # 기간이 예측 기준 시점 뒤에 시작하지 않음
    window(**{"from": "2026-08-21"}),                         # 기준 시점이 기간 시작 전
    window(to="2026-08-19"),                                  # 기준 시점이 기간 끝 뒤
])
def test_invalid_evaluation_requests_are_rejected(make_client, change):
    client = make_client(lambda ctx, payload: RESULT)

    res = client.post(f"{JOBS}/evaluation", json={**BODY, **change}, headers=HEADERS)

    assert res.status_code == 422


def test_evaluation_route_needs_the_internal_key(make_client):
    client = make_client(lambda ctx, payload: RESULT)
    assert client.post(f"{JOBS}/evaluation", json=BODY).status_code == 401


@pytest.mark.parametrize("result, ok", [
    (RESULT, True),
    ({**RESULT, "issueBasis": None, "reports": [], "precision": None}, True),
    ({k: v for k, v in RESULT.items() if k != "checks"}, False),   # 가정 대조 없음
    ({**RESULT, "target": None}, False),
    ({**RESULT, "matches": {}}, False),
    ({**RESULT, "schemaVersion": 2}, False),
])
def test_evaluation_result_shape_is_checked(result, ok):
    # 리포트 기간·근거 셀 접수일은 research가 저장할 때 확인한다(agent-evaluation.md 7.3). 여기서는 모양만 본다
    assert (check_result(JobType.EVALUATION, result) is None) is ok


def test_fake_evaluation_judges_every_question_off_without_reports_and_says_it_is_fake():
    ctx = JobContext(job_id="j1", as_of_date=date(2026, 8, 20), allowed_document_version_ids=frozenset())
    payload = {"window": {"quarter": "2026Q2", "start": "2026-07-01", "end": "2026-09-30"},
               "prediction": PREDICTION, "data_version": None}

    result = fake_evaluation_result(ctx, payload)

    assert check_result(JobType.EVALUATION, result) is None
    assert result["target"] == {"quarter": "2026Q2", "label": "2026Q2", "from": "2026-07-01", "to": "2026-09-30",
                                "asOfDate": "2026-08-20"}
    assert result["issueBasis"] is None and result["reports"] == [] and result["checks"] == []
    assert [m["questionId"] for m in result["matches"]] == ["q1", "q2"]
    assert {m["verdict"] for m in result["matches"]} == {"off"}
    assert result["meta"]["warnings"] == [FAKE_NOTICE]
