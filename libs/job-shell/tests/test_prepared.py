"""자료 준비 결과 확인과 저장(#431). 파일 형식은 docs/ai/api-spec.md 3.7."""

import json

import boto3
import pytest
from botocore.stub import ANY, Stubber

from job_shell.jobs.files import SAVE_FAILED_MESSAGE, LocalFileSource, S3FileSource
from job_shell.jobs.pipeline import JobContext, PipelineError
from job_shell.jobs.prepared import with_saved_result
from job_shell.jobs.results import INVALID_RESULT_MESSAGE

CTX = JobContext(job_id="j1", as_of_date=None, allowed_document_version_ids=None)
PAYLOAD = {"document_version_id": "51", "published_date": "2026-03-02"}
FIGURE = {"label": "설비투자", "value": 1200000000000, "unit": "원", "period": "2026"}
RESULT = {"summary": "2026년 예산서", "figures": [FIGURE], "tags": ["capex"]}


def run(storage, result):
    """정해진 결과를 돌려주는 파이프라인을 감싸 실행한다."""
    return with_saved_result(lambda ctx, payload: result, storage)(CTX, PAYLOAD)


def test_saves_the_contract_file_and_returns_the_result_as_is(tmp_path):
    assert run(LocalFileSource(str(tmp_path)), RESULT) == RESULT

    assert json.loads((tmp_path / "prepared" / "51.json").read_text()) == {
        "schemaVersion": 1, "documentVersionId": "51", "publishedDate": "2026-03-02", **RESULT, "summaryVersion": None}
    assert [p.name for p in (tmp_path / "prepared").iterdir()] == ["51.json"]   # 임시 파일이 남지 않는다


def test_saves_and_returns_the_summary_version(tmp_path):
    result = {**RESULT, "summaryVersion": " upload-summary-1:model "}

    returned = run(LocalFileSource(str(tmp_path)), result)

    assert returned == {**RESULT, "summaryVersion": "upload-summary-1:model"}
    assert json.loads((tmp_path / "prepared" / "51.json").read_text())["summaryVersion"] == "upload-summary-1:model"


@pytest.mark.parametrize("result", [
    {**RESULT, "summaryVersion": 3},
    {**RESULT, "summaryVersion": "  "},
    {**RESULT, "summaryVersion": "v" * 101},
    {**RESULT, "summary": None, "summaryVersion": "upload-summary-1:model"},
])
def test_bad_or_orphan_summary_version_is_dropped_without_failing(tmp_path, result):
    returned = run(LocalFileSource(str(tmp_path)), result)

    assert returned == {**result, "summaryVersion": None}
    assert json.loads((tmp_path / "prepared" / "51.json").read_text())["summaryVersion"] is None


@pytest.mark.parametrize("result", [
    None,
    {"summary": "요약", "figures": []},
    {**RESULT, "figures": [{**FIGURE, "value": None}]},
    {**RESULT, "figures": [{**FIGURE, "value": float("nan")}]},
    {**RESULT, "figures": [{**FIGURE, "value": "1200"}]},
    {**RESULT, "figures": [{**FIGURE, "unit": ""}]},
    {**RESULT, "figures": [{**FIGURE, "period": "2026년 1분기"}]},
])
def test_wrong_shape_fails_without_saving(tmp_path, result):
    with pytest.raises(PipelineError) as e:
        run(LocalFileSource(str(tmp_path)), result)
    assert e.value.user_message == INVALID_RESULT_MESSAGE
    assert not (tmp_path / "prepared").exists()


def test_log_does_not_contain_document_content(tmp_path, caplog):
    with pytest.raises(PipelineError):
        run(LocalFileSource(str(tmp_path)), {**RESULT, "figures": [{**FIGURE, "period": "문서 본문 일부"}]})
    assert "figures.0.period" in caplog.text and "문서 본문" not in caplog.text


def test_saves_to_s3_and_hides_the_failure_reason():
    client = boto3.client("s3", region_name="ap-northeast-2", aws_access_key_id="x", aws_secret_access_key="x")
    with Stubber(client) as stubber:
        stubber.add_response("put_object", {}, {"Bucket": "b", "Key": "prepared/51.json", "Body": ANY,
                                                "ContentType": "application/json"})
        stubber.add_client_error("put_object", service_error_code="AccessDenied", http_status_code=403)

        assert run(S3FileSource(client, "b"), RESULT) == RESULT
        with pytest.raises(PipelineError) as e:
            run(S3FileSource(client, "b"), RESULT)
    assert e.value.user_message == SAVE_FAILED_MESSAGE
