"""정리(SUMMARY) 작업(#630): 요청 검증, JobContext 고정, 멱등, 결과 모양 확인, 가짜 결과.
계약: docs/backend/ai-contract.md 2.18, docs/ai/agent-summary.md 7장."""

from datetime import date

import pytest

from conftest import HEADERS, wait_for
from job_shell.jobs.fake_analysis import FAKE_NOTICE, fake_summary_result
from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import JobContext
from job_shell.jobs.results import check_result

JOBS = "/internal/v1/jobs"
CARDS = [
    {"id": "t1", "kind": "table", "tableId": "20260318000532:D320000", "rows": [5, 6], "cols": [0, 1]},
    {"id": "m1", "kind": "memo", "text": "메모"},
    {"id": "n1", "kind": "doc", "docId": "news:77"},
    {"id": "s1", "kind": "summary", "summaryRunId": "30", "text": "예전 정리"},
    {"id": "a1", "kind": "analyst_view", "analystViewRunId": "7", "text": "의견"},
]
BODY = {
    "summaryRunId": "31",
    "asOfDate": "2026-03-31",
    "instruction": "  SKT 감가상각비와 영업이익 흐름을 세 줄로 정리해 줘  ",
    "selectedCardIds": ["t1", "m1"],
    "dataVersion": {"id": 3, "duckdbPath": "duckdb/finance-7.duckdb"},
    "allowedDocuments": [
        {"documentId": "17", "documentVersionId": "41", "role": "EVIDENCE", "company": "SKT", "publishedDate": "2026-02-10"},
    ],
    "canvas": {"canvasId": 5, "lastSeq": 120, "quarter": "2026년 1분기", "cards": CARDS, "links": []},
}
OK = {"schemaVersion": 1, "summary": {"claims": [], "body": "본문"}}


def test_summary_route_fixes_the_scope_in_the_context(make_client):
    seen = {}

    def pipeline(ctx, payload):
        seen.update(ctx=ctx, payload=payload)
        return OK

    client = make_client(pipeline)
    res = client.post(f"{JOBS}/summary", json=BODY, headers=HEADERS)

    assert res.status_code == 202
    assert wait_for(client, res.json()["jobId"], {"SUCCEEDED", "FAILED"})["status"] == "SUCCEEDED"
    assert seen["ctx"].as_of_date == date(2026, 3, 31)
    assert seen["ctx"].allowed_document_version_ids == frozenset({"41"})
    assert seen["ctx"].data_version.id == 3
    assert "as_of_date" not in seen["payload"]  # 기준 시점은 JobContext로만 넘긴다
    assert seen["payload"]["instruction"] == BODY["instruction"]  # 예전 요청의 지시는 거절하지 않고 그대로 둔다(agent는 읽지 않음)
    assert seen["payload"]["selected_card_ids"] == ["t1", "m1"]
    assert seen["payload"]["summary_run_id"] == "31"
    assert seen["payload"]["canvas"]["cards"] == CARDS


def test_same_summary_run_returns_the_same_job(make_client):
    client = make_client(lambda ctx, payload: OK)

    first = client.post(f"{JOBS}/summary", json=BODY, headers=HEADERS).json()["jobId"]
    again = client.post(f"{JOBS}/summary", json=BODY, headers=HEADERS).json()["jobId"]
    other = client.post(f"{JOBS}/summary", json={**BODY, "summaryRunId": "32"}, headers=HEADERS).json()["jobId"]

    assert first == again != other
    wait_for(client, first, {"SUCCEEDED"})
    wait_for(client, other, {"SUCCEEDED"})


@pytest.mark.parametrize("change", [{"instruction": None}, {"instruction": "   "}, {"instruction": "가" * 3000}])
def test_summary_instruction_is_no_longer_required_or_checked(make_client, change):
    """정리 Agent 재설계(#660, #663): 지시를 받지 않는다. 없거나 비거나 길어도 거절하지 않는다."""
    client = make_client(lambda ctx, payload: OK)
    body = {k: v for k, v in {**BODY, **change}.items() if v is not None}
    assert client.post(f"{JOBS}/summary", json=body, headers=HEADERS).status_code == 202


@pytest.mark.parametrize("change", [
    {"selectedCardIds": []},                                  # 고른 카드 없음
    {"selectedCardIds": [f"c{i}" for i in range(51)]},       # 50개 초과
    {"selectedCardIds": ["t1", "t1"]},                       # 중복
    {"selectedCardIds": ["t1", "nope"]},                     # 캔버스에 없는 카드
    {"allowedDocuments": [{"documentId": "17", "documentVersionId": "41", "role": "EVIDENCE",
                           "publishedDate": "2026-04-01"}]},  # 기준 시점 뒤 문서
    {"summaryRunId": ""},
])
def test_invalid_summary_requests_are_rejected(make_client, change):
    client = make_client(lambda ctx, payload: OK)
    assert client.post(f"{JOBS}/summary", json={**BODY, **change}, headers=HEADERS).status_code == 422


def test_summary_route_needs_the_internal_key(make_client):
    client = make_client(lambda ctx, payload: OK)
    assert client.post(f"{JOBS}/summary", json=BODY).status_code == 401


@pytest.mark.parametrize("result, ok", [
    (OK, True),
    ({"schemaVersion": 1}, False),
    ({"schemaVersion": 1, "summary": []}, False),
    ({"schemaVersion": 2, "summary": {"body": "본문"}}, True),   # 결과 v2(#660, #663): 주장 목록 없음
    ({"schemaVersion": 3, "summary": {"body": "본문", "insights": []}}, True),  # 결과 v3(AI 인사이트, #718)
    ({"schemaVersion": 4, "summary": {}}, False),
    ({"schemaVersion": 1, "summary": {"charts": []}}, True),
    ({"schemaVersion": 1, "summary": {"charts": "차트"}}, True),  # 차트 칸 형식은 research가 저장 때 보고 차트만 뺀다
])
def test_summary_result_shape_is_checked(result, ok):
    assert (check_result(JobType.SUMMARY, result) is None) is ok


CTX = JobContext(job_id="j1", as_of_date=date(2026, 3, 31), allowed_document_version_ids=frozenset())
PAYLOAD = {"summary_run_id": "31", "selected_card_ids": ["m1", "t1", "n1", "s1", "a1"],
           "canvas": {"canvas_id": 5, "last_seq": 120, "quarter": "2026년 1분기", "cards": CARDS, "links": []}}


def test_fake_summary_cites_only_selected_table_cards_and_skips_news_summary_and_analyst_view_cards():
    result = fake_summary_result(CTX, PAYLOAD)

    assert check_result(JobType.SUMMARY, result) is None
    assert result["schemaVersion"] == 3
    summary = result["summary"]
    assert "claims" not in summary and "gaps" not in summary  # 결과 v2(#660, #663)부터 없음
    assert summary["insights"] == []  # 결과 v3(AI 인사이트, #718): 칸은 늘 있다
    assert summary["body"] == "고른 표 카드 1의 첫 셀(가짜 요약) [20260318000532:D320000#r5c0]."
    assert summary["cites"] == [{"cite": "[20260318000532:D320000#r5c0]", "cardId": "t1", "label": "고른 표 카드의 첫 셀",
                                 "source": "공시", "publishedDate": "2026-03-31"}]
    assert summary["title"] == "가짜 요약" and summary["charts"] == []  # 계약 칸(agent-summary.md 7.3)을 늘 채운다
    assert result["meta"]["skippedCards"] == [{"cardId": "n1", "reason": "NEWS_NOT_SUPPORTED"},
                                              {"cardId": "s1", "reason": "SUMMARY_NOT_SUPPORTED"},
                                              {"cardId": "a1", "reason": "ANALYST_VIEW_NOT_SUPPORTED"}]
    assert FAKE_NOTICE in result["meta"]["warnings"]
    assert result["meta"]["blankedInsights"] == 0 and result["meta"]["opinionLines"] == 0


def test_fake_summary_without_a_selected_table_still_has_a_body():
    result = fake_summary_result(CTX, {**PAYLOAD, "selected_card_ids": ["m1"]})

    assert check_result(JobType.SUMMARY, result) is None
    assert result["summary"]["cites"] == []
    assert result["summary"]["body"] == FAKE_NOTICE  # 본문이 비는 결과가 되지 않게 한다
