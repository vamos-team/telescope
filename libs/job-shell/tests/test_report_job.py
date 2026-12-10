"""보고서 생성(REPORT) 작업(#830): 요청 검증, JobContext 고정, 멱등, 결과 모양 확인, 가짜 결과.
계약: docs/backend/ai-contract.md 2.21, 설계 docs/ai/agent-report.md."""

from datetime import date

import pytest

from conftest import HEADERS, wait_for
from job_shell.jobs.fake_analysis import FAKE_NOTICE, fake_report_result
from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import JobContext
from job_shell.jobs.results import check_result

JOBS = "/internal/v1/jobs"
CARDS = [
    {"id": "m1", "kind": "memo", "text": "SKT 영업이익\n두 번째 줄"},
    {"id": "t1", "kind": "table", "tableId": "20260318000532:D320000", "rows": [5], "cols": [0]},
]
BODY = {
    "reportRunId": "11",
    "asOfDate": "2026-03-31",
    "dataVersion": None,
    "allowedDocuments": [],
    "canvas": {"canvasId": 5, "lastSeq": 9, "quarter": "2026년 1분기", "cards": CARDS,
               "links": [{"source": "m1", "target": "t1"}]},
    "bundleCardIds": ["m1", "t1"],
    "bundleName": "SKT 영업이익",
}
OK = {"schemaVersion": 1, "report": {"title": "제목"}, "meta": {"warnings": []}}


def test_report_route_fixes_scope_and_passes_bundle(make_client):
    seen = {}

    def pipeline(ctx, payload):
        seen.update(ctx=ctx, payload=payload)
        return OK

    client = make_client(pipeline)
    res = client.post(f"{JOBS}/report", json=BODY, headers=HEADERS)

    assert res.status_code == 202
    assert wait_for(client, res.json()["jobId"], {"SUCCEEDED", "FAILED"})["status"] == "SUCCEEDED"
    assert seen["ctx"].as_of_date == date(2026, 3, 31)
    assert seen["ctx"].data_version is None  # 판이 없어도 받는다(ai-contract 2.21)
    assert "as_of_date" not in seen["payload"]
    assert seen["payload"]["report_run_id"] == "11"
    assert seen["payload"]["bundle_card_ids"] == ["m1", "t1"]
    assert seen["payload"]["bundle_name"] == "SKT 영업이익"
    assert seen["payload"]["canvas"]["cards"] == CARDS


def test_same_report_run_returns_same_job(make_client):
    client = make_client(lambda ctx, payload: OK)

    first = client.post(f"{JOBS}/report", json=BODY, headers=HEADERS).json()["jobId"]
    again = client.post(f"{JOBS}/report", json=BODY, headers=HEADERS).json()["jobId"]
    other = client.post(f"{JOBS}/report", json={**BODY, "reportRunId": "12"}, headers=HEADERS).json()["jobId"]

    assert first == again != other
    wait_for(client, first, {"SUCCEEDED"})
    wait_for(client, other, {"SUCCEEDED"})


@pytest.mark.parametrize("change", [
    {"bundleCardIds": []},                                    # 묶음 카드 없음
    {"bundleCardIds": ["m1", "m1"]},                          # 중복
    {"bundleCardIds": ["m1", "x9"]},                          # 캔버스에 없는 카드
    {"bundleCardIds": ["t1"]},                                # 메모 없음
    {"bundleCardIds": [f"c{i}" for i in range(201)]},         # 200장 초과
    {"bundleName": ""},
    {"bundleName": "가" * 42},                                # 41자 초과
    {"reportRunId": ""},
    {"allowedDocuments": [{"documentId": "17", "documentVersionId": "41", "role": "EVIDENCE",
                           "publishedDate": "2026-04-01"}]},  # 기준 시점 뒤 문서
])
def test_report_rejects_bad_requests(make_client, change):
    client = make_client(lambda ctx, payload: OK)
    assert client.post(f"{JOBS}/report", json={**BODY, **change}, headers=HEADERS).status_code == 422


def test_report_route_needs_the_internal_key(make_client):
    client = make_client(lambda ctx, payload: OK)
    assert client.post(f"{JOBS}/report", json=BODY).status_code == 401


@pytest.mark.parametrize("result, ok", [
    (OK, True),
    ({"schemaVersion": 1, "report": {}}, False),              # meta 없음
    ({"schemaVersion": 1, "report": [], "meta": {}}, False),
    ({"schemaVersion": 2, "report": {}, "meta": {}}, False),
])
def test_report_result_shape_is_checked(result, ok):
    assert (check_result(JobType.REPORT, result) is None) is ok


CTX = JobContext(job_id="j1", as_of_date=date(2026, 3, 31), allowed_document_version_ids=frozenset())
PAYLOAD = {"report_run_id": "11", "bundle_card_ids": ["m1", "t1"], "bundle_name": "SKT 영업이익",
           "canvas": {"canvas_id": 5, "last_seq": 9, "quarter": "2026년 1분기", "cards": CARDS, "links": []}}


def test_fake_report_result_follows_contract_fake_mode():
    result = fake_report_result(CTX, PAYLOAD)

    assert check_result(JobType.REPORT, result) is None
    report = result["report"]
    assert report["title"] == "SKT 영업이익"  # 첫 메모 첫 줄
    assert report["bundle"] == {"name": "SKT 영업이익", "cardIds": ["m1", "t1"], "memoCardIds": ["m1"]}
    blocks = [b for s in report["sections"] for b in s["blocks"]]
    assert [b["type"] for b in blocks] == ["text"]
    assert report["asOfDate"] == "2026-03-31"
    assert result["meta"]["warnings"] == [FAKE_NOTICE]
