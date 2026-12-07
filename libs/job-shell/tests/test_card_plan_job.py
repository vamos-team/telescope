"""프롬프트 카드 구성(CARD_PLAN) 작업(#527): 요청 검증, JobContext 고정, 멱등, 결과 모양 확인, 가짜 결과.
계약: docs/backend/card-plan.md 5·7장."""

from datetime import date

import pytest

from conftest import HEADERS, wait_for
from job_shell.jobs.fake_analysis import FAKE_NOTICE, fake_card_plan_result
from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import DataVersionScope, JobContext
from job_shell.jobs.results import CARD_PLAN_MAX_CARDS, CARD_PLAN_MAX_LINKS, check_result

JOBS = "/internal/v1/jobs"
CARDS = [
    {"id": "t1", "kind": "table", "tableId": "20260310000123:D310000", "rows": [3, 5], "cols": [0, 1]},
    {"id": "m1", "kind": "memo", "text": "메모"},
]
BODY = {
    "cardPlanRunId": "12",
    "asOfDate": "2026-03-31",
    "prompt": "  SKT 해킹 사태로 영업이익이 전년 대비 감소  ",
    "dataVersion": {"id": 7, "duckdbPath": "duckdb/finance-7.duckdb", "embed": "model@rev"},
    "allowedDocuments": [
        {"documentId": "41", "documentVersionId": "88", "role": "EVIDENCE", "company": "SKT",
         "publishedDate": "2026-02-05", "docVersion": "ir:00159023:2025Q4@a1b2c3"},
    ],
    "canvas": {"canvasId": 5, "lastSeq": 12, "quarter": "2026년 1분기", "cards": CARDS, "links": []},
}
EMPTY = {"cards": [], "links": []}


def test_card_plan_route_fixes_the_scope_in_the_context_and_keeps_the_prompt_in_the_payload(make_client):
    seen = {}

    def pipeline(ctx, payload):
        seen.update(ctx=ctx, payload=payload)
        return EMPTY

    client = make_client(pipeline)
    res = client.post(f"{JOBS}/card-plan", json=BODY, headers=HEADERS)

    assert res.status_code == 202
    assert wait_for(client, res.json()["jobId"], {"SUCCEEDED", "FAILED"})["status"] == "SUCCEEDED"
    assert seen["ctx"].as_of_date == date(2026, 3, 31)
    assert seen["ctx"].allowed_document_version_ids == frozenset({"88"})
    assert seen["ctx"].data_version.id == 7
    assert "as_of_date" not in seen["payload"]  # 기준 시점은 JobContext로만 넘긴다
    assert seen["payload"]["prompt"] == "SKT 해킹 사태로 영업이익이 전년 대비 감소"
    assert seen["payload"]["card_plan_run_id"] == "12"
    assert seen["payload"]["canvas"]["cards"] == CARDS  # 이미 있는 카드를 다시 제안하지 않게 넘긴다(P5)


def test_same_card_plan_run_returns_the_same_job(make_client):
    client = make_client(lambda ctx, payload: EMPTY)

    first = client.post(f"{JOBS}/card-plan", json=BODY, headers=HEADERS).json()["jobId"]
    again = client.post(f"{JOBS}/card-plan", json=BODY, headers=HEADERS).json()["jobId"]
    other = client.post(f"{JOBS}/card-plan", json={**BODY, "cardPlanRunId": "13"}, headers=HEADERS).json()["jobId"]

    assert first == again != other
    wait_for(client, first, {"SUCCEEDED"})
    wait_for(client, other, {"SUCCEEDED"})


@pytest.mark.parametrize("change", [
    {"prompt": "   "},                                        # 공백만
    {"prompt": "가" * 501},                                   # 500자 초과
    {"cardPlanRunId": ""},
    {"asOfDate": None},                                       # 기준 시점은 필수
    {"canvas": None},
    {"allowedDocuments": [{"documentId": "41", "documentVersionId": "88", "role": "EVIDENCE",
                           "publishedDate": "2026-04-01"}]},  # 기준 시점 뒤 문서
])
def test_invalid_card_plan_requests_are_rejected(make_client, change):
    client = make_client(lambda ctx, payload: EMPTY)

    res = client.post(f"{JOBS}/card-plan", json={**BODY, **change}, headers=HEADERS)

    assert res.status_code == 422


def test_card_plan_route_needs_the_internal_key(make_client):
    client = make_client(lambda ctx, payload: EMPTY)
    assert client.post(f"{JOBS}/card-plan", json=BODY).status_code == 401


def card(key, kind="table"):
    return {"key": key, "kind": kind}


@pytest.mark.parametrize("result, ok", [
    ({"cards": [card("p1"), card("p2", "doc")], "links": [{"source": "p1", "target": "p2"}]}, True),
    ({"cards": [], "links": [], "meta": {"warnings": ["없음"]}}, True),            # 빈 배치안은 성공(P10)
    ({"cards": [card("p1")]}, False),                                             # links 없음
    ({"cards": {}, "links": []}, False),
    ({"cards": [card("p1"), card("p1")], "links": []}, False),                    # 임시 키 중복
    ({"cards": [{"key": " ", "kind": "table"}], "links": []}, False),             # 빈 키
    ({"cards": [{"key": "p1"}], "links": []}, False),                             # kind 없음
    ({"cards": ["p1"], "links": []}, False),
    ({"cards": [], "links": ["p1-p2"]}, False),
    ({"cards": [card(f"p{i}") for i in range(CARD_PLAN_MAX_CARDS + 1)], "links": []}, False),
    ({"cards": [], "links": [{"source": "a", "target": "b"}] * (CARD_PLAN_MAX_LINKS + 1)}, False),
])
def test_card_plan_result_shape_is_checked(result, ok):
    # 종류별 필드·범위·memo·reason은 research가 확인한다(card-plan.md 3장). 여기서는 모양만 본다
    assert (check_result(JobType.CARD_PLAN, result) is None) is ok


CTX = JobContext(job_id="j1", as_of_date=date(2026, 3, 31), allowed_document_version_ids=frozenset({"88"}),
                 data_version=DataVersionScope(id=7, duckdb_path="duckdb/finance-7.duckdb"))
PAYLOAD = {"card_plan_run_id": "12", "prompt": "문장",
           "canvas": {"canvas_id": 5, "last_seq": 12, "quarter": "2026년 1분기", "cards": CARDS, "links": []}}


def test_fake_card_plan_suggests_the_canvas_table_and_says_it_is_fake():
    result = fake_card_plan_result(CTX, PAYLOAD)

    assert check_result(JobType.CARD_PLAN, result) is None
    assert result["cards"] == [{"key": "p1", "kind": "table", "tableId": "20260310000123:D310000", "rows": [3, 5],
                                "cols": [0, 1], "reason": "캔버스에 있는 표와 같은 표(가짜 제안)"}]
    assert result["links"] == []
    assert result["meta"]["warnings"] == [FAKE_NOTICE]


@pytest.mark.parametrize("ctx, cards", [
    (CTX, [{"id": "m1", "kind": "memo"}]),                                                 # 표 카드 없음
    (JobContext(job_id="j1", as_of_date=date(2026, 3, 31), allowed_document_version_ids=frozenset()), CARDS),  # 판 없음
])
def test_fake_card_plan_without_a_table_or_version_is_an_empty_plan_with_a_reason(ctx, cards):
    result = fake_card_plan_result(ctx, {**PAYLOAD, "canvas": {**PAYLOAD["canvas"], "cards": cards}})

    assert check_result(JobType.CARD_PLAN, result) is None
    assert result["cards"] == [] and result["links"] == []
    assert FAKE_NOTICE in result["meta"]["warnings"] and len(result["meta"]["warnings"]) == 2
