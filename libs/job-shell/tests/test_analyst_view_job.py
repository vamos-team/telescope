"""애널리스트 Agent(ANALYST_VIEW) 작업(#657): 요청 검증, JobContext 고정, 멱등, 결과 모양 확인, 가짜 결과.
계약: docs/backend/ai-contract.md 2.19."""

from datetime import date

import pytest

from conftest import HEADERS, wait_for
from job_shell.jobs.fake_analysis import FAKE_NOTICE, fake_analyst_view_result
from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import JobContext
from job_shell.jobs.results import check_result

JOBS = "/internal/v1/jobs"
CARDS = [
    {"id": "t1", "kind": "table", "tableId": "20260318000532:D320000", "rows": [5], "cols": [0]},
    {"id": "d1", "kind": "doc", "docId": "17"},
    {"id": "n1", "kind": "doc", "docId": "news:0123456789abcdef"},
    {"id": "a1", "kind": "analyst_view", "analystViewRunId": "6", "text": "예전 의견"},
]
BODY = {
    "analystViewRunId": "7",
    "asOfDate": "2026-03-31",
    "company": "SKT",
    "selectedCardIds": ["d1", "n1"],
    "dataVersion": {"id": 3, "duckdbPath": "duckdb/finance-7.duckdb"},
    "allowedDocuments": [
        {"documentId": "17", "documentVersionId": "41", "role": "EVIDENCE", "company": "SKT", "publishedDate": "2026-02-10"},
    ],
    "canvas": {"canvasId": 5, "lastSeq": 120, "quarter": "2026년 1분기", "cards": CARDS, "links": []},
}
OK = {"schemaVersion": 1, "opinion": {"label": "BUY"}, "targetDirection": {"label": "KEEP"}, "summary": {"body": "본문"}}


def test_analyst_view_route_fixes_the_scope_in_the_context_and_keeps_the_company_in_the_payload(make_client):
    seen = {}

    def pipeline(ctx, payload):
        seen.update(ctx=ctx, payload=payload)
        return OK

    client = make_client(pipeline)
    res = client.post(f"{JOBS}/analyst-view", json=BODY, headers=HEADERS)

    assert res.status_code == 202
    assert wait_for(client, res.json()["jobId"], {"SUCCEEDED", "FAILED"})["status"] == "SUCCEEDED"
    assert seen["ctx"].as_of_date == date(2026, 3, 31)
    assert seen["ctx"].allowed_document_version_ids == frozenset({"41"})
    assert seen["ctx"].data_version.id == 3
    assert "as_of_date" not in seen["payload"]  # 기준 시점은 JobContext로만 넘긴다
    assert seen["payload"]["company"] == "SKT"
    assert seen["payload"]["selected_card_ids"] == ["d1", "n1"]
    assert seen["payload"]["analyst_view_run_id"] == "7"
    assert seen["payload"]["canvas"]["cards"] == CARDS


def test_same_analyst_view_run_returns_the_same_job(make_client):
    client = make_client(lambda ctx, payload: OK)

    first = client.post(f"{JOBS}/analyst-view", json=BODY, headers=HEADERS).json()["jobId"]
    again = client.post(f"{JOBS}/analyst-view", json=BODY, headers=HEADERS).json()["jobId"]
    other = client.post(f"{JOBS}/analyst-view", json={**BODY, "analystViewRunId": "8"}, headers=HEADERS).json()["jobId"]

    assert first == again != other
    wait_for(client, first, {"SUCCEEDED"})
    wait_for(client, other, {"SUCCEEDED"})


@pytest.mark.parametrize("change", [
    {"company": "SKB"},                                       # 3사 밖
    {"company": None},
    {"dataVersion": None},                                    # 재무 격자가 필요해 판 없이 받지 않는다
    {"selectedCardIds": []},                                  # 고른 카드 없음
    {"selectedCardIds": [f"c{i}" for i in range(51)]},       # 50개 초과
    {"selectedCardIds": ["d1", "d1"]},                       # 중복
    {"selectedCardIds": ["d1", "nope"]},                     # 캔버스에 없는 카드
    {"allowedDocuments": [{"documentId": "17", "documentVersionId": "41", "role": "EVIDENCE",
                           "publishedDate": "2026-04-01"}]},  # 기준 시점 뒤 문서
    {"analystViewRunId": ""},
])
def test_invalid_analyst_view_requests_are_rejected(make_client, change):
    client = make_client(lambda ctx, payload: OK)
    assert client.post(f"{JOBS}/analyst-view", json={**BODY, **change}, headers=HEADERS).status_code == 422


def test_analyst_view_route_needs_the_internal_key(make_client):
    client = make_client(lambda ctx, payload: OK)
    assert client.post(f"{JOBS}/analyst-view", json=BODY).status_code == 401


@pytest.mark.parametrize("result, ok", [
    (OK, True),
    ({"schemaVersion": 1, "opinion": {}, "targetDirection": {}}, False),           # 요약 없음
    ({"schemaVersion": 1, "opinion": "BUY", "targetDirection": {}, "summary": {}}, False),
    ({"schemaVersion": 2, "opinion": {}, "targetDirection": {}, "summary": {}}, False),
    ({**OK, "predictedPrice": 128901.5}, True),  # 계약 밖 칸은 research가 저장하지 않는다
])
def test_analyst_view_result_shape_is_checked(result, ok):
    assert (check_result(JobType.ANALYST_VIEW, result) is None) is ok


CTX = JobContext(job_id="j1", as_of_date=date(2026, 3, 31), allowed_document_version_ids=frozenset({"41"}))
PAYLOAD = {"analyst_view_run_id": "7", "company": "SKT", "selected_card_ids": ["n1", "a1", "d1", "t1"],
           "allowed_documents": [{"document_id": "17", "document_version_id": "41", "role": "EVIDENCE",
                                  "company": "SKT", "published_date": "2026-02-10", "doc_version": None}],
           "canvas": {"canvas_id": 5, "last_seq": 120, "quarter": "2026년 1분기", "cards": CARDS, "links": []}}


def test_fake_analyst_view_cites_the_first_allowed_document_card_and_skips_analyst_view_cards():
    result = fake_analyst_view_result(CTX, PAYLOAD)

    assert check_result(JobType.ANALYST_VIEW, result) is None
    assert result["company"] == "SKT"
    assert result["opinion"]["label"] == "HOLD" and result["targetDirection"]["label"] == "KEEP"
    assert result["currentPrice"] is None and "predictedPrice" not in result
    assert result["summary"]["cites"] == [{"cite": "[doc:41]", "cardId": "d1", "publishedDate": "2026-02-10"}]
    assert result["summary"]["body"].endswith("[doc:41]")
    assert result["evidenceCardIds"] == ["d1"]
    assert result["meta"]["skippedCards"] == [{"cardId": "a1", "reason": "ANALYST_VIEW_NOT_SUPPORTED"}]
    assert FAKE_NOTICE in result["meta"]["warnings"]


def test_fake_analyst_view_without_an_allowed_document_card_has_no_cite():
    result = fake_analyst_view_result(CTX, {**PAYLOAD, "selected_card_ids": ["n1", "t1"]})

    assert check_result(JobType.ANALYST_VIEW, result) is None
    assert result["summary"]["cites"] == [] and result["evidenceCardIds"] == []
    assert result["summary"]["body"] == FAKE_NOTICE
