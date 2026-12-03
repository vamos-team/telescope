"""가짜 모드 검토 결과(#218): 계약 모양이고, 근거가 요청의 캔버스·허용 문서 안에 있으며 기준 시점을 넘지 않는다."""

from datetime import date

from job_shell.jobs.fake_analysis import FAKE_NOTICE, fake_analysis_result, fake_prediction_result
from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import JobContext
from job_shell.jobs.results import check_result

CTX = JobContext(job_id="j1", as_of_date=date(2026, 3, 31), allowed_document_version_ids=frozenset({"41"}))
PAYLOAD = {
    "analysis_run_id": "12",
    "data_version": None,
    "allowed_documents": [{"document_id": "17", "document_version_id": "41", "role": "EVIDENCE",
                           "company": "SKT", "published_date": "2026-02-10"}],
    "canvas": {"canvas_id": 5, "last_seq": 120, "quarter": "2026년 1분기", "links": [], "cards": [
        {"id": "m1", "kind": "memo", "text": "메모"},
        {"id": "t1", "kind": "table", "tableId": "SKT_2026Q1_is", "rows": [3, 5], "cols": [0, 1]},
        {"id": "d1", "kind": "dash", "panel": "kpi"},
    ]},
}


def test_cites_only_the_canvas_table_and_allowed_documents():
    result = fake_analysis_result(CTX, PAYLOAD)

    assert check_result(JobType.ANALYSIS, result) is None
    claim = result["review"]["claims"][0]
    assert [e["cite"] for e in claim["evidence"]] == ["[SKT_2026Q1_is#r3c0]", "[doc:41]"]
    assert all(e["publishedDate"] <= "2026-03-31" for e in claim["evidence"])
    assert claim["verdict"] == "충분"
    fact = result["review"]["insights"][0]["facts"][0]
    assert fact["cite"] == "[SKT_2026Q1_is#r3c0]" and fact["publishedDate"] == "2026-03-31"
    assert result["review"]["findings"][0]["cardId"] == "t1"


def test_meta_reports_skipped_dashboards_and_missing_data_version_and_says_it_is_fake():
    result = fake_analysis_result(CTX, PAYLOAD)

    meta = result["meta"]
    assert meta["skippedCards"] == [{"cardId": "d1", "reason": "DASH_NOT_SUPPORTED"}]
    assert meta["dataVersionId"] is None
    assert FAKE_NOTICE in meta["warnings"] and len(meta["warnings"]) == 2
    assert FAKE_NOTICE in result["review"]["overall"]["text"]


def test_empty_canvas_still_has_the_contract_shape():
    payload = {"data_version": {"id": 3, "duckdb_path": "x"}, "allowed_documents": [],
               "canvas": {"canvas_id": 5, "last_seq": 0, "quarter": "2026년 1분기", "cards": [], "links": []}}

    result = fake_analysis_result(CTX, payload)

    assert check_result(JobType.ANALYSIS, result) is None
    assert result["review"]["claims"][0]["evidence"] == []
    assert result["review"]["claims"][0]["verdict"] == "부족"
    assert result["review"]["insights"][0]["facts"] == []
    assert result["meta"]["warnings"] == [FAKE_NOTICE] and result["meta"]["dataVersionId"] == 3


def test_skips_table_cards_without_a_table_id():
    payload = {**PAYLOAD, "canvas": {**PAYLOAD["canvas"], "cards": [
        {"id": "t0", "kind": "table", "tableId": " ", "rows": [1], "cols": [0]},
        {"id": "t1", "kind": "table", "rows": [1], "cols": [0]},
        {"id": "t2", "kind": "table", "tableId": "KT_2026Q1_is", "rows": [2], "cols": [1]},
    ]}}

    result = fake_analysis_result(CTX, payload)

    assert result["review"]["claims"][0]["evidence"][0]["cite"] == "[KT_2026Q1_is#r2c1]"
    assert result["review"]["findings"][0]["cardId"] == "t2"


PREDICTION_PAYLOAD = {
    "prediction_run_id": "7", "analysis_run_id": "12", "data_version": None, "allowed_documents": [],
    "review": {"claims": [
        {"id": "c1", "text": "감가상각비 증가", "verdict": "충분", "tags": ["da"], "evidence": [
            {"cite": "[SKT_2026Q1_is#r3c1]", "publishedDate": "2026-03-10"}, {"cite": "[doc:41]", "publishedDate": "2026-02-10"}]},
        {"id": "c2", "text": "근거 없는 주장", "verdict": "충분", "evidence": []},
    ]},
}


def test_fake_prediction_cites_only_the_selected_claims_evidence():
    result = fake_prediction_result(CTX, PREDICTION_PAYLOAD)

    assert check_result(JobType.PREDICTION, result) is None
    assert len(result["questions"]) == 1
    assert result["questions"][0]["cite"] == ["[SKT_2026Q1_is#r3c1]", "[doc:41]"]
    assert result["assumptions"] == [{"tag": "fake", "name": "가짜 가정", "value": 0, "cite": "[SKT_2026Q1_is#r3c1]",
                                      "period": "가짜", "publishedDate": "2026-03-10"}]
    assert FAKE_NOTICE in result["meta"]["warnings"]
    # 리포트 절도 질문과 같은 근거만 쓴다
    assert [sec["cite"] for sec in result["report"]["sections"]] == [["[SKT_2026Q1_is#r3c1]", "[doc:41]"]]


def test_fake_prediction_without_claims_still_has_the_contract_shape():
    result = fake_prediction_result(CTX, {"review": {}})

    assert check_result(JobType.PREDICTION, result) is None
    assert result["questions"] == [] and result["assumptions"] == []
    assert result["report"]["sections"] == []
