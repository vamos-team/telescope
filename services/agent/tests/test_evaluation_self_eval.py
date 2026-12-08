"""④' 자체 평가(`evaluation/self_eval.py`) 단위 테스트. 네트워크 없이 가짜 공급원·LLM으로 검증한다."""

from datetime import date

from job_shell.jobs.pipeline import DataVersionScope, JobContext

from evaluation.pipeline import (
    NO_REPORT_SUMMARY,
    EvaluationInput,
    QuarterValue,
    run_evaluation,
)
from evaluation.reports import ReportFetch, Window
from evaluation.self_eval import (
    SelfDocChunk,
    build_doc_evidences,
    build_financial_evidences,
    make_self_evaluator,
    self_evaluate,
)
from prediction.pipeline import Target

AS_OF = date(2026, 9, 30)
CTX = JobContext(
    job_id="e-self-1",
    as_of_date=AS_OF,
    allowed_document_version_ids=None,
    data_version=DataVersionScope(id=7, duckdb_path="x.duckdb"),
)
TARGET = Target("017670", "SK텔레콤", "61220")
WINDOW = Window(date(2026, 7, 1), date(2026, 9, 30))

PAYLOAD = {
    "evaluation_run_id": "ev-self-1",
    "prediction_run_id": "p1",
    "prediction_as_of_date": "2026-03-31",
    "window": {"quarter": "2026Q2", "start": "2026-07-01", "end": "2026-09-30"},
    "prediction": {
        "questions": [
            {"topic": "영업이익 반등", "q": "2분기 영업이익이 전년 대비 크게 반등할 수 있나요?", "why": "", "level": "높음", "cite": ["[x]"]},
            {"topic": "배당 확대", "q": "하반기 특별배당 계획이 있나요?", "why": "", "level": "보통", "cite": ["[y]"]},
        ],
        "assumptions": [
            {"tag": "rev", "name": "매출액", "value": 17000.0, "cite": "[t#r0c0]", "period": "2025Q4", "publishedDate": "2026-03-18"},
            {"tag": "opi", "name": "영업이익", "value": 1100.0, "cite": "[t#r3c0]", "period": "2025Q4", "publishedDate": "2026-03-18"},
        ],
    },
    "review": {"claims": [{"id": "c1", "text": "AI DC 설비투자(CapEx)가 2분기에 집중 집행될 전망이다"}]},
}

ROWS = [
    QuarterValue("revenue", "2025Q4", 4_500_000_000_000, "[t#r0c0]"),
    QuarterValue("revenue", "2025Q2", 4_400_000_000_000, "[p#r0c0]"),
    QuarterValue("revenue", "2026Q1", 4_450_000_000_000, "[q#r0c0]"),
    QuarterValue("revenue", "2026Q2", 4_400_000_000_000, "[u#r0c0]"),
    QuarterValue("op_income", "2025Q4", 300_000_000_000, "[t#r3c0]"),
    QuarterValue("op_income", "2025Q2", 400_000_000_000, "[p#r3c0]"),
    QuarterValue("op_income", "2026Q1", 300_000_000_000, "[q#r3c0]"),
    QuarterValue("op_income", "2026Q2", 500_000_000_000, "[u#r3c0]"),
    QuarterValue("capex", "2025Q2", 500_000_000_000, "[p#r8c0]"),
    QuarterValue("capex", "2026Q2", 750_000_000_000, "[u#r8c0]"),
]


def _fake_llm(outputs: list):
    seq = list(outputs)
    seen = []

    def llm(messages, schema):
        seen.append(messages)
        return seq.pop(0)

    llm.seen = seen
    return llm


def test_build_financial_evidences_ranks_by_change_and_computes_yoy_qoq():
    rows_map = {(r.account, r.period): r for r in ROWS}
    evidences = build_financial_evidences("2026Q2", rows_map)
    assert len(evidences) == 3
    # 영업이익 QoQ +66.7%가 가장 큰 변동이라 첫 번째
    assert evidences[0]["cite"] == "[u#r3c0]"
    assert "500.0십억원" in evidences[0]["text"]
    assert "+25.0%" in evidences[0]["text"]
    assert "+66.7%" in evidences[0]["text"]
    # CapEx YoY +50.0%가 두 번째
    assert evidences[1]["cite"] == "[u#r8c0]"
    assert "+50.0%" in evidences[1]["text"]


def test_build_doc_evidences_enforces_evaluation_window():
    inp = EvaluationInput(CTX, "2026Q2", WINDOW, [], [], [], {})
    chunks = [
        SelfDocChunk("[doc:1]", "IR", date(2026, 3, 15), "예측 전 IR", "기준 시점 이전 자료는 빠져야 함"),
        SelfDocChunk("[doc:2]", "IR", date(2026, 8, 5), "2Q26 실적 IR", "AI DC 가동률 상승으로 영업이익 개선"),
        SelfDocChunk("[doc:3]", "뉴스", date(2026, 10, 2), "평가 기간 후 뉴스", "평가 기간 뒤 자료는 빠져야 함"),
    ]
    out = build_doc_evidences(inp, chunks)
    assert [x["cite"] for x in out] == ["[doc:2]"]


def test_run_evaluation_uses_self_eval_when_no_reports():
    llm = _fake_llm([{
        "issues": [
            {"id": "i1", "title": "영업이익 500.0십억원으로 전년 대비 +25.0% 반등", "cites": ["[u#r3c0]", "[doc:2]"]},
            {"id": "i2", "title": "설비투자 750.0십억원으로 +50.0% 증가", "cites": ["[u#r8c0]"]},
        ],
        "matches": [
            {"question": "q1", "issue": "i1", "reason": "영업이익이 +25.0% 반등해 질문 방향과 일치한다."},
            {"question": "q2", "issue": None, "reason": "특별배당 관련 내용은 공시 실적과 IR에서 확인되지 않는다."},
        ],
        "missed": [
            {"issue": "i2", "kind": "not_asked", "claims": ["c1"], "reason": "CapEx 증가 주장이 있었으나 질문으로 뽑지 않았다."},
        ],
        "summary": "영업이익 500.0십억원 반등은 정확히 짚었으나 설비투자 +50.0% 증가 쟁점은 놓쳤다.",
    }])

    def quarter_source(ctx, accounts):
        return [r for r in ROWS if r.account in accounts]

    def doc_source(inp):
        return [SelfDocChunk("[doc:2]", "IR", date(2026, 8, 5), "2Q26 IR", "영업이익 개선")]

    res = run_evaluation(
        CTX,
        PAYLOAD,
        llm=llm,
        quarter_source=quarter_source,
        report_source=lambda code, w: ReportFetch([], []),
        target=TARGET,
        self_evaluate=make_self_evaluator(quarter_source, llm, doc_source=doc_source),
    )

    assert res["issueBasis"] == "self"
    assert res["reports"] == []
    assert res["precision"] == 50
    assert res["recall"] == 50
    assert [i["cites"] for i in res["issues"]] == [["[u#r3c0]", "[doc:2]"], ["[u#r8c0]"]]
    assert all(i["reports"] == [] for i in res["issues"])
    assert res["matches"][0]["verdict"] == "hit"
    assert res["matches"][1]["verdict"] == "off"
    assert res["missed"][0]["kind"] == "not_asked"
    assert res["missed"][0]["claims"] == ["c1"]
    assert res["meta"]["blankedTexts"] == []
    assert res["meta"]["droppedIds"] == 0


def test_self_eval_drops_invalid_cites_and_blanks_unsupported_numbers():
    llm = _fake_llm([{
        "issues": [
            {"id": "i1", "title": "영업이익 9,999.0십억원 폭증", "cites": ["[u#r3c0]", "[fake:999]"]},
        ],
        "matches": [
            {"question": "q1", "issue": "i1", "reason": "근거 없는 888.0십억원 상승"},
            {"question": "q2", "issue": "i99", "reason": "없는 쟁점 ID"},
        ],
        "missed": [],
        "summary": "근거 없는 숫자 777.0십억원이 섞인 총평",
    }])

    def quarter_source(ctx, accounts):
        return [r for r in ROWS if r.account in accounts]

    res = run_evaluation(
        CTX,
        PAYLOAD,
        llm=llm,
        quarter_source=quarter_source,
        report_source=lambda code, w: ReportFetch([], []),
        target=TARGET,
        self_evaluate=make_self_evaluator(quarter_source, llm),
    )

    assert res["issueBasis"] == "self"
    assert res["issues"][0]["cites"] == ["[u#r3c0]"]
    assert res["issues"][0]["title"] == "영업이익 2Q26 실적"
    assert "issues[0].title" in res["meta"]["blankedTexts"]
    assert "matches[0].reason" in res["meta"]["blankedTexts"]
    assert "summary" in res["meta"]["blankedTexts"]
    assert res["meta"]["droppedIds"] == 2
    assert "공시·실적 쟁점" in res["summary"]


def test_self_eval_returns_none_when_no_evidences():
    llm = _fake_llm([])
    res = run_evaluation(
        CTX,
        PAYLOAD,
        llm=llm,
        quarter_source=lambda ctx, accounts: [],
        report_source=lambda code, w: ReportFetch([], []),
        target=TARGET,
        self_evaluate=make_self_evaluator(lambda ctx, accounts: [], llm),
    )
    assert res["issueBasis"] is None
    assert res["summary"] == NO_REPORT_SUMMARY
    assert llm.seen == []


def test_self_eval_retries_once_on_schema_error():
    llm = _fake_llm([
        {"bad": "schema"},
        {
            "issues": [{"id": "i1", "title": "영업이익 반등", "cites": ["[u#r3c0]"]}],
            "matches": [{"question": "q1", "issue": "i1", "reason": "영업이익 반등과 일치"}],
            "missed": [],
            "summary": "영업이익 반등 쟁점을 맞혔다.",
        },
    ])
    inp = EvaluationInput(
        CTX,
        "2026Q2",
        WINDOW,
        [{"id": "q1", "topic": "영업이익", "q": "2분기 영업이익 반등?"}],
        [],
        [],
        {("op_income", "2026Q2"): QuarterValue("op_income", "2026Q2", 500e9, "[u#r3c0]")},
    )
    sec = self_evaluate(inp, llm=llm)
    assert sec is not None
    assert sec.basis == "self"
    assert len(llm.seen) == 2
