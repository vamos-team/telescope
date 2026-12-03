"""등록된 파이프라인의 반환 모양 확인(ai-contract 2.15). 실제 모드에서만 감싼다."""

import pytest
from fastapi.testclient import TestClient

import sample_entrypoint
from conftest import ANALYSIS_BODY, HEADERS, PREDICTION_BODY, make_settings, wait_for
from job_shell.jobs.models import JobType
from job_shell.jobs.results import INVALID_RESULT_MESSAGE, check_result
from job_shell.main import create_app

JOBS = "/internal/v1/jobs"
REVIEW_RESULT = {"schemaVersion": 1, "review": {"claims": []}}
QUESTIONS_RESULT = {"schemaVersion": 1, "report": {"title": "t", "summary": "s", "sections": []},
                    "questions": [], "assumptions": []}


@pytest.mark.parametrize(
    "job_type, result, ok",
    [
        (JobType.ANALYSIS, REVIEW_RESULT, True),
        (JobType.ANALYSIS, {"schemaVersion": 1}, False),
        (JobType.ANALYSIS, {"schemaVersion": 1, "review": []}, False),
        (JobType.ANALYSIS, {"schemaVersion": 2, "review": {}}, False),
        (JobType.ANALYSIS, {"schemaVersion": True, "review": {}}, False),
        (JobType.PREDICTION, QUESTIONS_RESULT, True),
        (JobType.PREDICTION, {"schemaVersion": 1, "questions": []}, False),
        # report는 PR #284부터 정식 결과 필드다(#332)
        (JobType.PREDICTION, {"schemaVersion": 1, "questions": [], "assumptions": []}, False),
        (JobType.PREDICTION, {**QUESTIONS_RESULT, "report": "리포트"}, False),
        (JobType.PREDICTION, ["질문"], False),
        # 자료 준비는 모양이 정해질 때까지(#134) 객체인지만 본다
        (JobType.DOCUMENT_PREPARATION, {"anything": 1}, True),
        (JobType.DOCUMENT_PREPARATION, None, False),
    ],
)
def test_check_result(job_type, result, ok):
    assert (check_result(job_type, result) is None) == ok


def test_reason_names_keys_but_not_content():
    reason = check_result(JobType.ANALYSIS, {"schemaVersion": 1, "review": "문서 본문 일부"})
    assert "review" in reason and "문서 본문" not in reason


@pytest.fixture
def client(db_path, tmp_path):
    settings = make_settings(db_path, pipeline_mode="real", pipeline_entrypoint="sample_entrypoint:register_all",
                             file_storage_dir=str(tmp_path))
    sample_entrypoint.RESULTS.clear()
    with TestClient(create_app(settings)) as c:
        yield c


@pytest.mark.parametrize("path, body, key, result", [
    ("analysis", ANALYSIS_BODY, "analysis", REVIEW_RESULT),
    ("prediction", PREDICTION_BODY, "prediction", QUESTIONS_RESULT),
])
def test_contract_shaped_result_is_kept(client, path, body, key, result):
    sample_entrypoint.RESULTS[key] = result
    job_id = client.post(f"{JOBS}/{path}", json=body, headers=HEADERS).json()["jobId"]

    done = wait_for(client, job_id, {"SUCCEEDED", "FAILED"})

    assert done["status"] == "SUCCEEDED" and done["result"] == result


@pytest.mark.parametrize("path, body, key, result", [
    ("analysis", ANALYSIS_BODY, "analysis", {"schemaVersion": 1, "note": "문서 본문 일부"}),
    ("prediction", PREDICTION_BODY, "prediction", {"questions": []}),
])
def test_wrong_shaped_result_fails_with_a_plain_message(client, path, body, key, result):
    sample_entrypoint.RESULTS[key] = result
    job_id = client.post(f"{JOBS}/{path}", json=body, headers=HEADERS).json()["jobId"]

    done = wait_for(client, job_id, {"SUCCEEDED", "FAILED"})

    assert done["status"] == "FAILED"
    assert done["errorMessage"] == INVALID_RESULT_MESSAGE
    assert done["result"] is None


def test_fake_mode_is_not_checked(db_path):
    with TestClient(create_app(make_settings(db_path))) as c:
        job_id = c.post(f"{JOBS}/document-preparation",
                        json={"documentId": "d1", "documentVersionId": "v1", "fileStorageKey": "k"},
                        headers=HEADERS).json()["jobId"]
        done = wait_for(c, job_id, {"SUCCEEDED", "FAILED"})
    assert done["status"] == "SUCCEEDED" and done["result"] == {"fake": True}


def test_fake_prediction_result_has_the_contract_shape(db_path):
    with TestClient(create_app(make_settings(db_path))) as c:
        job_id = c.post(f"{JOBS}/prediction", json=PREDICTION_BODY, headers=HEADERS).json()["jobId"]
        done = wait_for(c, job_id, {"SUCCEEDED", "FAILED"})
    assert done["status"] == "SUCCEEDED"
    assert check_result(JobType.PREDICTION, done["result"]) is None


def test_fake_analysis_result_has_the_contract_shape(db_path):
    with TestClient(create_app(make_settings(db_path))) as c:
        job_id = c.post(f"{JOBS}/analysis", json=ANALYSIS_BODY, headers=HEADERS).json()["jobId"]
        done = wait_for(c, job_id, {"SUCCEEDED", "FAILED"})
    assert done["status"] == "SUCCEEDED"
    assert check_result(JobType.ANALYSIS, done["result"]) is None
