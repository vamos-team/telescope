"""주장 만들기(CLAIM) 작업(#498): 요청 검증, JobContext 고정, 멱등, 결과 확인, 가짜 결과."""

from datetime import date

import pytest

from conftest import HEADERS, wait_for
from job_shell.jobs.fake_analysis import FAKE_NOTICE, fake_claim_result
from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import JobContext
from job_shell.jobs.results import check_result

JOBS = "/internal/v1/jobs"
CARDS = [
    {"id": "t1", "kind": "table", "tableId": "SKT_2026Q1_is", "rows": [3, 5], "cols": [0, 1]},
    {"id": "m1", "kind": "memo", "text": "메모"},
    {"id": "x9", "kind": "table", "tableId": "KT_2026Q1_is", "rows": [1], "cols": [0]},
]
CLAIM_BODY = {
    "claimRunId": "31",
    "asOfDate": "2026-06-30",
    "userPrompt": "  SKT는 감가상각비 감소로 수익성이 개선됐다는 주장을 하려고 해  ",
    "selectedCardIds": ["t1", "m1"],
    "dataVersion": {"id": 3, "duckdbPath": "duckdb/finance-7.duckdb"},
    "allowedDocuments": [
        {"documentId": "d1", "documentVersionId": "v1", "role": "EVIDENCE", "company": "SKT", "publishedDate": "2026-05-10"},
    ],
    "canvas": {"canvasId": 5, "lastSeq": 12, "quarter": "2026년 2분기", "cards": CARDS, "links": []},
}


def test_claim_route_fixes_the_scope_in_the_context_and_keeps_the_prompt_in_the_payload(make_client):
    seen = {}

    def pipeline(ctx, payload):
        seen.update(ctx=ctx, payload=payload)
        return {"schemaVersion": 1, "claim": {"statement": "주장"}}

    client = make_client(pipeline)
    res = client.post(f"{JOBS}/claim", json=CLAIM_BODY, headers=HEADERS)

    assert res.status_code == 202
    body = wait_for(client, res.json()["jobId"], {"SUCCEEDED", "FAILED"})
    assert body["status"] == "SUCCEEDED"
    assert seen["ctx"].as_of_date == date(2026, 6, 30)
    assert seen["ctx"].allowed_document_version_ids == frozenset({"v1"})
    assert seen["ctx"].data_version.id == 3
    assert "as_of_date" not in seen["payload"]  # 기준 시점은 JobContext로만 넘긴다
    assert seen["payload"]["user_prompt"] == "SKT는 감가상각비 감소로 수익성이 개선됐다는 주장을 하려고 해"
    assert seen["payload"]["selected_card_ids"] == ["t1", "m1"]
    assert seen["payload"]["claim_run_id"] == "31"


def test_same_claim_run_returns_the_same_job(make_client):
    client = make_client(lambda ctx, payload: {"schemaVersion": 1, "claim": {}})

    first = client.post(f"{JOBS}/claim", json=CLAIM_BODY, headers=HEADERS).json()["jobId"]
    again = client.post(f"{JOBS}/claim", json=CLAIM_BODY, headers=HEADERS).json()["jobId"]
    other = client.post(f"{JOBS}/claim", json={**CLAIM_BODY, "claimRunId": "32"}, headers=HEADERS).json()["jobId"]

    assert first == again != other
    wait_for(client, first, {"SUCCEEDED"})
    wait_for(client, other, {"SUCCEEDED"})


@pytest.mark.parametrize("change", [
    {"userPrompt": "   "},                                    # 공백만
    {"userPrompt": "가" * 2001},                              # 2,000자 초과
    {"selectedCardIds": []},                                  # 고른 카드 없음
    {"selectedCardIds": [f"c{i}" for i in range(51)]},       # 50개 초과
    {"selectedCardIds": ["t1", "t1"]},                       # 중복
    {"selectedCardIds": ["t1", "nope"]},                     # 캔버스에 없는 카드
    {"allowedDocuments": [{"documentId": "d1", "documentVersionId": "v1", "role": "EVIDENCE",
                           "publishedDate": "2026-07-01"}]},  # 기준 시점 뒤 문서
    {"claimRunId": ""},
])
def test_invalid_claim_requests_are_rejected(make_client, change):
    client = make_client(lambda ctx, payload: {"schemaVersion": 1, "claim": {}})

    res = client.post(f"{JOBS}/claim", json={**CLAIM_BODY, **change}, headers=HEADERS)

    assert res.status_code == 422


def test_claim_route_needs_the_internal_key(make_client):
    client = make_client(lambda ctx, payload: {"schemaVersion": 1, "claim": {}})
    assert client.post(f"{JOBS}/claim", json=CLAIM_BODY).status_code == 401


@pytest.mark.parametrize("result, ok", [
    ({"schemaVersion": 1, "claim": {"statement": "주장"}}, True),
    ({"schemaVersion": 1}, False),
    ({"schemaVersion": 1, "claim": []}, False),
    ({"schemaVersion": 2, "claim": {}}, False),
])
def test_claim_result_shape_is_checked(result, ok):
    assert (check_result(JobType.CLAIM, result) is None) is ok


CTX = JobContext(job_id="j1", as_of_date=date(2026, 6, 30), allowed_document_version_ids=frozenset())
PAYLOAD = {"claim_run_id": "31", "user_prompt": "  주장 방향  ", "selected_card_ids": ["m1", "t1"],
           "canvas": {"canvas_id": 5, "last_seq": 12, "quarter": "2026년 2분기", "cards": CARDS, "links": []}}


def test_fake_claim_cites_only_a_selected_table_card_and_says_it_is_fake():
    result = fake_claim_result(CTX, PAYLOAD)

    assert check_result(JobType.CLAIM, result) is None
    claim = result["claim"]
    assert claim["statement"] == "주장 방향"
    assert claim["support"] == [{"text": "고른 표 카드의 첫 셀(가짜 사실)", "cites": ["[SKT_2026Q1_is#r3c0]"]}]
    assert claim["cites"][0] == {"cite": "[SKT_2026Q1_is#r3c0]", "cardId": "t1", "label": "고른 표 카드의 첫 셀",
                                 "source": "공시", "publishedDate": "2026-06-30"}
    assert claim["gaps"] == [FAKE_NOTICE] and claim["against"] == []
    assert result["meta"]["usedCardIds"] == ["m1", "t1"]
    assert FAKE_NOTICE in result["meta"]["warnings"]


def test_fake_claim_without_a_selected_table_still_has_the_contract_shape():
    result = fake_claim_result(CTX, {**PAYLOAD, "selected_card_ids": ["m1"]})

    assert check_result(JobType.CLAIM, result) is None
    assert result["claim"]["support"] == [] and result["claim"]["cites"] == []
    assert result["claim"]["gaps"] == [FAKE_NOTICE]  # 확인 뒤 모두 비는 결과가 되지 않게 빈 곳은 채운다
