"""PREDICTION 파이프라인을 가짜 예측모델·가짜 LLM으로 확인한다. 체크포인트와 네트워크를 쓰지 않는다."""

import copy
import json
from datetime import date, timedelta

import pytest
from job_shell.jobs.pipeline import JobContext, PipelineError

from prediction import pipeline as P
from prediction.pipeline import DocChunk, FinRow, Target
from prediction.questions import Question
from prediction.schema import EVIDENCE_TYPES, FIN_ACCOUNTS, PRELIM_METRICS, PredictionInput, PredictionOutput

AS_OF = date(2026, 3, 31)
CTX = JobContext(job_id="j1", as_of_date=AS_OF, allowed_document_version_ids=frozenset({"41", "42"}))
TARGET = Target("017670", "SK텔레콤", "61220")
CLAIM_CITE = "[20260318000532:D320000#r5c1]"
PAYLOAD = {
    "prediction_run_id": "p1",
    "analysis_run_id": "a1",
    "data_version": {"id": 3, "duckdb_path": "x.duckdb"},
    "allowed_documents": [{"document_version_id": "41", "role": "EVIDENCE", "published_date": "2026-02-10"}],
    "review": {"claims": [{
        "id": "c1", "text": "AI DC 감가상각 증가분은 하반기부터 반영된다", "tags": ["da"],
        "evidence": [
            {"cite": CLAIM_CITE, "label": "SKT 감가상각비 590.7십억원", "source": "공시", "publishedDate": "2026-03-18"},
            {"cite": "[doc:41]", "label": "AI DC 가동률 상승으로 감가상각 부담 확대", "source": "IR", "publishedDate": "2026-02-10"},
            # 발행일이 없는 근거와 기준 시점 뒤 근거는 인용할 수 없다
            {"cite": "[nodate]", "label": "발행일 없음", "source": "공시"},
            {"cite": "[after]", "label": "기준 시점 뒤", "source": "공시", "publishedDate": "2026-04-30"},
            {"cite": "[baddate]", "label": "읽을 수 없는 발행일", "source": "공시", "publishedDate": "2026 계획"},
        ],
    }],
    # 검토 ② 계산이 만든 사실. 같은 칸의 cite가 있으면 그 재무 칸이 질문·가정의 근거가 된다
    "insights": [{"id": "moves", "title": "크게 움직인 계정", "facts": [
        {"text": "SKT 매출액 2025Q4 16000.0십억원", "cite": "[revenue:2025Q4]", "publishedDate": "2026-03-18"},
        {"text": "SKT 영업이익 2025Q4 1800.0십억원", "cite": "[op_income:2025Q4]", "publishedDate": "2026-03-18"},
    ]}]},
}


def _rows() -> list[FinRow]:
    rows = []
    for i, period in enumerate(["2025Q2", "2025Q3", "2025Q4"]):
        for account, base in (("revenue", 8.0e12), ("op_income", 0.9e12), ("depreciation", 1.7e12)):
            rows.append(FinRow(account=account, period=period, value=base * (1 + i * 0.5), cite=f"[{account}:{period}]",
                               published_date=date(2026, 3, 18) if period == "2025Q4" else date(2025, 11, 14)))
    # 기준 시점 이후 공시(2026년 1분기 보고서)는 빠져야 한다
    rows.append(FinRow(account="revenue", period="2026Q1", value=4.5e12, cite="[late]", published_date=date(2026, 5, 15)))
    return rows


def _docs(ctx, allowed, claims) -> list[DocChunk]:
    return [
        DocChunk(cite="[doc:41]", source_type="NEWS", published_date=date(2026, 3, 2), text="SKT AI 데이터센터 투자 확대"),
        DocChunk(cite="[doc:42]", source_type="NEWS", published_date=date(2026, 4, 2), text="기준 시점 이후 기사"),
        DocChunk(cite="[doc:7]", source_type="NEWS", published_date=date(2026, 3, 2), text="허용 문서 밖 기사"),
    ]


class FakeModel:
    """입력을 기록하고, 첫 문장과 가장 최근 분기 영업이익을 가리키는 출력을 낸다."""

    def __init__(self) -> None:
        self.seen: PredictionInput | None = None

    def __call__(self, inp: PredictionInput) -> PredictionOutput:
        self.seen = inp
        last = inp.input_1_dashboard.quarters[-1]
        chunks = [c.chunk_id for c in inp.input_2_chunks]
        return PredictionOutput.model_validate({
            "tuple_prediction": {
                "opinion": {"label": "BUY", "probs": {"BUY": 0.75, "HOLD": 0.24, "SELL": 0.01}, "non_buy_prob": 0.25},
                "target_price": {"predicted_price": None, "predicted_return_pct": 41.9, "base_current_price": None,
                                 "direction": {"label": "KEEP", "probs": {"DOWN": 0.1, "KEEP": 0.8, "UP": 0.1}}},
                "analysis_type": None,
                "agenda_weights": [{"keyword": "데이터센터", "weight": 0.75}],
                "evidence_types": {k: (0.9 if k == "segment" else 0.1) for k in EVIDENCE_TYPES},
                "surprise": {"label": "BEAT", "probs": {"BEAT": 0.5, "INLINE": 0.3, "MISS": 0.2}},
            },
            "grounding_pointers": {
                "cell_pointer": {
                    "top_cells": [{"table": "fin_grid", "account": "op_income", "period": last, "weight": 0.7},
                                  {"table": "fin_grid", "account": "cash", "period": last, "weight": 0.01}],
                    "fin_heatmap_2d": None,
                    "prelim_weights": dict.fromkeys(PRELIM_METRICS, 0.0),
                    "account_weights": dict.fromkeys(FIN_ACCOUNTS, 0.0),
                },
                "context_pointer": [{"chunk_id": cid, "weight": 1.0 if i == 0 else 0.0} for i, cid in enumerate(chunks)],
            },
            "model": {"name": "fake", "revision": "r1", "embed_model": None, "embed_revision": None, "warnings": []},
        })


def _report(**kw) -> dict:
    r = {"title": "AI DC 투자 부담 속 수익성 방어가 관건", "summary": "실적은 기대에 부합했고 매수 관점을 유지한다.",
         "sections": [{"heading": "감가상각 부담", "body": "감가상각비 590.7십억원이 이어진다.", "cite": [CLAIM_CITE]}]}
    r.update(kw)
    return r


def _draft(*questions, report=None) -> dict:
    return {"report": report or _report(), "questions": list(questions)}


def _question(**kw) -> dict:
    q = {"topic": "AI DC 수익성", "tags": ["da"], "q": "AI DC 감가상각 부담은 언제 정점인가요?",
         "why": "감가상각비 590.7십억원이 이어지고 모델이 사업부 근거를 높게 봤다", "level": "높음", "cite": [CLAIM_CITE]}
    q.update(kw)
    return q


class FakeLLM:
    def __init__(self, *answers) -> None:
        self.answers = list(answers)
        self.calls: list[list[dict]] = []

    def __call__(self, messages, schema):
        self.calls.append(messages)
        return self.answers.pop(0)


def _run(llm, model=None, rows=None, docs=_docs, payload=None):
    return P.run_prediction(CTX, payload or PAYLOAD, predict=model or FakeModel(), backend="fake", llm=llm,
                            fin_source=lambda ctx, dv: _rows() if rows is None else rows, doc_source=docs, target=TARGET)


def test_result_shape_and_signals():
    model = FakeModel()
    llm = FakeLLM(_draft(_question(), _question(level="보통", topic="수익성", cite=["[op_income:2025Q4]"],
                                                     why="영업이익 1800.0십억원")))
    result = _run(llm, model)

    assert set(result) == {"schemaVersion", "report", "questions", "assumptions", "meta"}
    assert [q["level"] for q in result["questions"]] == ["높음", "보통"]
    signals = result["meta"]["signals"]
    assert signals["model"] == {"backend": "fake", "name": "fake", "revision": "r1"}
    assert signals["evidenceTypes"][0] == {"type": "segment", "name": "사업부", "prob": 0.9}
    assert signals["focusCells"] == [{"table": "fin_grid", "account": "op_income", "name": "영업이익", "period": "2025Q4",
                                      "cite": "[op_income:2025Q4]", "weight": 0.7}]  # 가벼운 칸(cash 0.01)은 빠진다
    assert signals["focusChunks"][0]["cite"] == "[doc:41]"
    assert signals["missingInputs"] == P.MISSING_INPUTS
    assert result["meta"]["dataVersionId"] == 3
    # 예상 수익률은 보고서에 남지만 LLM에는 가지 않는다
    assert signals["expectedReturnPct"] == 41.9
    assert "expectedReturnPct" not in llm.calls[0][1]["content"]


def test_model_chunk_ids_never_leave_the_pipeline():
    llm = FakeLLM(_draft(_question()))
    result = _run(llm)
    assert '"c_0' not in json.dumps(result, ensure_ascii=False)
    assert "c_0" not in llm.calls[0][1]["content"]


def test_as_of_date_filters_rows_and_chunks():
    model = FakeModel()
    result = _run(FakeLLM(_draft(_question())), model)
    inp = model.seen
    assert inp.as_of_date == AS_OF
    assert inp.input_1_dashboard.quarters == ["2025Q2", "2025Q3", "2025Q4"]
    assert inp.lever.mode == "EARN_PREVIEW"
    assert all(c.published_date <= AS_OF for c in inp.input_2_chunks)
    # 주장의 IR 근거 + 허용 문서 조각(기준 시점 이후 1건 제외). 공시 근거는 문장으로 넣지 않는다
    assert [c.text for c in inp.input_2_chunks] == ["AI DC 가동률 상승으로 감가상각 부담 확대", "SKT AI 데이터센터 투자 확대"]
    assert "기준 시점 이후 공시된 재무 수치 1칸을 뺐습니다" in result["meta"]["warnings"]
    assert "허용 문서 밖의 문서 조각 1개를 뺐습니다" in result["meta"]["warnings"]


def test_assumptions_come_from_rows_in_billions_only_when_reviewed():
    result = _run(FakeLLM(_draft(_question())))
    assert result["assumptions"] == [
        {"tag": "rev", "name": "매출액", "value": 16000.0, "cite": "[revenue:2025Q4]", "period": "2025Q4", "publishedDate": "2026-03-18"},
        {"tag": "opi", "name": "영업이익", "value": 1800.0, "cite": "[op_income:2025Q4]", "period": "2025Q4", "publishedDate": "2026-03-18"},
    ]
    # 감가상각비 칸은 검토 결과에 없어 research가 범위(C10)에서 뺄 근거다
    assert "가정 'da'의 근거 칸이 검토 결과에 없어 만들지 않았습니다" in result["meta"]["warnings"]


def test_citable_is_review_cites_and_allowed_docs_only():
    llm = FakeLLM(_draft(_question(cite=[CLAIM_CITE, "[nodate]", "[after]", "[baddate]", "[depreciation:2025Q4]", "[doc:41]", "[doc:7]"])))
    result = _run(llm)
    assert result["questions"][0]["cite"] == [CLAIM_CITE, "[doc:41]"]
    sent = json.loads(llm.calls[0][1]["content"])
    cites = {c["cite"] for c in sent["citable"]}
    assert cites == {CLAIM_CITE, "[doc:41]", "[revenue:2025Q4]", "[op_income:2025Q4]"}
    # LLM이 고른 5개 + 검토 근거 3개(발행일 없음·기준 시점 뒤·읽을 수 없음) + 허용 문서 밖 조각 1개
    assert result["meta"]["droppedCites"] == 9
    assert "발행일이 없거나 기준 시점 뒤인 검토 근거 3개를 뺐습니다" in result["meta"]["warnings"]


def test_focus_cell_cite_only_when_reviewed():
    model = FakeModel()
    result = _run(FakeLLM(_draft(_question())), model)
    assert result["meta"]["signals"]["focusCells"][0]["cite"] == "[op_income:2025Q4]"


def test_no_rows_before_as_of_fails_without_fallback():
    late = [r for r in _rows() if r.cite == "[late]"]
    with pytest.raises(PipelineError, match="재무 수치가 없어"):
        _run(FakeLLM(), rows=late)


def test_llm_retries_once_then_fails():
    ok = _run(FakeLLM(_draft(), _draft(_question())))
    assert len(ok["questions"]) == 1
    llm = FakeLLM({"bad": 1}, {"questions": [{"topic": "x"}]})
    with pytest.raises(PipelineError, match="질문을 만들지 못했습니다"):
        _run(llm)
    assert len(llm.calls) == 2
    assert "스키마와 맞지 않습니다" in llm.calls[1][-1]["content"]


def test_long_title_is_rewritten():
    # 화면 한 줄을 넘는 제목은 스키마 오류로 한 번 다시 쓰게 한다
    llm = FakeLLM(_draft(_question(), report=_report(title="가" * 29)), _draft(_question()))
    result = _run(llm)
    assert len(llm.calls) == 2 and "title" in llm.calls[1][-1]["content"]
    assert result["report"]["title"] == _report()["title"]


def test_model_failure_is_pipeline_error():
    def boom(inp):
        raise RuntimeError("CUDA out of memory /secret/path")

    with pytest.raises(PipelineError) as e:
        _run(FakeLLM(), model=boom)
    assert e.value.user_message == "예측 모델을 실행하지 못했습니다."


def test_check_questions_drops_unknown_cites_and_numbers():
    citable = {CLAIM_CITE: "SKT 감가상각비 590.7십억원 (+5.5%)", "[doc:41]": "AI DC 가동률 상승"}
    qs = [
        Question(**_question(cite=[CLAIM_CITE, "[made-up]"])),
        Question(**_question(why="2025년 4분기 감가상각비가 700십억원으로 늘었다")),  # 근거에 없는 700 → why 비움
        Question(**_question(q="영업이익률 12%를 유지할 수 있나요?")),  # q에 없는 숫자 → 질문 제외
        Question(**_question(cite=["[made-up]"])),  # 근거를 모두 잃음 → 질문 제외
        Question(**_question(why="2025Q4 +5.5% 늘었다")),  # 기간 표기는 검사하지 않는다
    ]
    kept, checks = P.check_questions(qs, citable)
    assert [k["why"] for k in kept] == [qs[0].why, "", "2025Q4 +5.5% 늘었다"]
    assert kept[0]["cite"] == [CLAIM_CITE]
    assert checks == {"droppedCites": 2, "blankedTexts": ["questions[1].why", "questions[2].q"], "droppedQuestions": 2}


def test_number_check_keeps_sign_and_unit():
    citable = {CLAIM_CITE: "SKT 감가상각비 590.7십억원 (+5.5%), 영업이익 -12.9%"}
    ok = ["감가상각비 590.7십억원", "5.5% 늘었다", "+5.5%", "12.9% 줄었다", "-12.9%", "2026-03-18 공시"]
    bad = ["감가상각비 590.7조원", "-5.5%", "+12.9%", "5.5%p"]
    qs = [Question(**_question(why=w)) for w in ok + bad]
    kept, checks = P.check_questions(qs, citable)
    assert [k["why"] for k in kept] == ok + [""] * len(bad)


def test_topic_and_heading_numbers_are_checked():
    kept, checks = P.check_questions([Question(**_question(topic="영업이익 999조원"))], {CLAIM_CITE: "감가상각비 590.7십억원"})
    assert kept[0]["topic"] == "" and checks["blankedTexts"] == ["questions[0].topic"]
    report = P.Report(**_report(sections=[{"heading": "영업이익 999조원", "body": "감가상각비 부담", "cite": [CLAIM_CITE]}]))
    checked, blanked, _ = P.check_report(report, {CLAIM_CITE: "감가상각비 590.7십억원"})
    assert checked["sections"] == [] and blanked == ["report.sections[0]"]


def test_llm_sees_only_evidence_before_as_of():
    llm = FakeLLM(_draft(_question()))
    _run(llm)
    sent = json.loads(llm.calls[0][1]["content"])
    assert {e["cite"] for c in sent["claims"] for e in c["evidence"]} == {CLAIM_CITE, "[doc:41]"}


def test_non_finite_fin_value_is_rejected():
    with pytest.raises(ValueError):
        FinRow(account="revenue", period="2025Q4", value=float("nan"), cite="[x]", published_date=date(2026, 3, 18))


def test_same_cite_is_checked_per_evidence_item():
    # 같은 cite를 정상 근거(기준일 당일)와 기준 시점 뒤 근거가 함께 쓴다. 정상 문장만 모델·LLM·인용 목록에 남아야 한다
    payload = copy.deepcopy(PAYLOAD)
    payload["review"]["claims"][0]["evidence"] = [
        {"cite": "[doc:41]", "label": "AI DC 가동률 상승", "source": "IR", "publishedDate": "2026-03-31"},
        {"cite": "[doc:41]", "label": "2분기 영업이익 급증 전망", "source": "IR", "publishedDate": "2026-04-30"},
        {"cite": CLAIM_CITE, "label": "SKT 감가상각비 590.7십억원", "source": "공시", "publishedDate": "2026-03-18"},
    ]
    model, llm = FakeModel(), FakeLLM(_draft(_question(cite=["[doc:41]"])))
    result = _run(llm, model, docs=lambda ctx, a, c: [], payload=payload)

    model_texts = [(c.text, c.published_date) for c in model.seen.input_2_chunks]
    assert model_texts == [("AI DC 가동률 상승", date(2026, 3, 31))]
    sent = json.loads(llm.calls[0][1]["content"])
    assert [e["label"] for c in sent["claims"] for e in c["evidence"]] == ["AI DC 가동률 상승", "SKT 감가상각비 590.7십억원"]
    assert sent["claims"][0]["text"] == PAYLOAD["review"]["claims"][0]["text"]  # 주장 본문은 그대로
    assert "급증" not in next(c["label"] for c in sent["citable"] if c["cite"] == "[doc:41]")
    assert "발행일이 없거나 기준 시점 뒤인 검토 근거 1개를 뺐습니다" in result["meta"]["warnings"]


def _evidence_payload(*evidence):
    payload = copy.deepcopy(PAYLOAD)
    payload["review"]["claims"][0]["evidence"] = list(evidence)
    return payload


def test_review_doc_cites_outside_allowed_documents_are_dropped():
    # 발행일은 정상이지만 허용 문서(41·42) 밖인 문서 근거. 대괄호가 없어도 같은 규칙이다
    payload = _evidence_payload(
        {"cite": "[doc:41]", "label": "AI DC 가동률 상승", "source": "IR", "publishedDate": "2026-02-10"},
        {"cite": "[doc:7]", "label": "범위 밖 IR 문장", "source": "IR", "publishedDate": "2026-02-10"},
        {"cite": "doc:8#f1", "label": "범위 밖 뉴스 문장", "source": "뉴스", "publishedDate": "2026-02-10"},
        {"cite": CLAIM_CITE, "label": "SKT 감가상각비 590.7십억원", "source": "공시", "publishedDate": "2026-03-18"},
    )
    model, llm = FakeModel(), FakeLLM(_draft(_question(cite=["[doc:41]"])))
    result = _run(llm, model, docs=lambda ctx, a, c: [], payload=payload)

    assert [c.text for c in model.seen.input_2_chunks] == ["AI DC 가동률 상승"]
    sent = json.loads(llm.calls[0][1]["content"])
    assert [e["cite"] for c in sent["claims"] for e in c["evidence"]] == ["[doc:41]", CLAIM_CITE]
    assert {c["cite"] for c in sent["citable"]} >= {"[doc:41]", CLAIM_CITE}
    assert not {"[doc:7]", "doc:8#f1"} & {c["cite"] for c in sent["citable"]}
    assert "허용 문서 밖의 검토 근거 2개를 뺐습니다" in result["meta"]["warnings"]


def test_empty_allowed_documents_drop_every_review_doc_cite():
    # 허용 문서가 0개면 문서 근거는 하나도 통과하지 않는다. 글이 하나도 없으니 실패하고, 전체 문서로 되돌리지 않는다
    ctx = JobContext(job_id="j2", as_of_date=AS_OF, allowed_document_version_ids=frozenset())
    model, llm = FakeModel(), FakeLLM(_draft(_question()))
    with pytest.raises(PipelineError, match="IR·뉴스 문장이 없어"):
        P.run_prediction(ctx, PAYLOAD, predict=model, backend="fake", llm=llm, fin_source=lambda c, d: _rows(),
                         doc_source=lambda c, a, cl: [], target=TARGET)
    assert model.seen is None and not llm.calls


def test_table_and_text_are_both_required():
    # 최소 입력: 재무 격자 하나 + 글 하나. 글만 있거나 표만 있으면 실패한다
    with pytest.raises(PipelineError, match="재무 수치가 없어"):
        _run(FakeLLM(_draft(_question())), rows=[])
    no_ir = _evidence_payload(
        {"cite": CLAIM_CITE, "label": "SKT 감가상각비 590.7십억원", "source": "공시", "publishedDate": "2026-03-18"})
    with pytest.raises(PipelineError, match="IR·뉴스 문장이 없어"):
        _run(FakeLLM(_draft(_question())), docs=lambda ctx, a, c: [], payload=no_ir)


def test_source_warnings_reach_meta():
    model, llm = FakeModel(), FakeLLM(_draft(_question()))
    result = P.run_prediction(CTX, PAYLOAD, predict=model, backend="fake", llm=llm,
                              fin_source=lambda c, d: P.Fetched(_rows(), ["재무 경고"]),
                              doc_source=lambda c, a, cl: P.Fetched(_docs(c, a, cl), ["문서 경고"]), target=TARGET)
    assert {"재무 경고", "문서 경고"} <= set(result["meta"]["warnings"])


def test_fin_row_without_cite_feeds_the_model_but_is_never_cited():
    rows = [r if (r.account, r.period) != ("op_income", "2025Q4") else r.model_copy(update={"cite": None}) for r in _rows()]
    model, llm = FakeModel(), FakeLLM(_draft(_question()))
    result = _run(llm, model, rows=rows)
    grid = model.seen.input_1_dashboard
    assert grid.fin_grid["op_income"][grid.quarters.index("2025Q4")] is not None
    sent = json.loads(llm.calls[0][1]["content"])
    assert all(c["cite"] for c in sent["citable"])
    assert all(x["cite"] for x in result["assumptions"])


def test_allowed_doc_text_is_citable_even_when_review_has_the_cite():
    # 검토 label은 "가동률 상승", 허용 문서 조각은 "가동률 80%". 같은 cite로 80%를 묻는 질문은 통과해야 한다
    payload = _evidence_payload(
        {"cite": "[doc:41]", "label": "AI DC 가동률 상승", "source": "IR", "publishedDate": "2026-02-10"},
        {"cite": CLAIM_CITE, "label": "SKT 감가상각비 590.7십억원", "source": "공시", "publishedDate": "2026-03-18"},
    )
    docs = lambda ctx, a, c: [DocChunk(cite="[doc:41]", source_type="IR", published_date=date(2026, 2, 10), text="AI DC 가동률 80%")]
    llm = FakeLLM(_draft(_question(q="AI DC 가동률 80%는 언제까지 유지되나요?", why="가동률이 80%다", cite=["[doc:41]"])))
    result = _run(llm, docs=docs, payload=payload)
    assert [q["q"] for q in result["questions"]] == ["AI DC 가동률 80%는 언제까지 유지되나요?"]
    citable = {c["cite"]: c["label"] for c in json.loads(llm.calls[0][1]["content"])["citable"]}
    assert citable["[doc:41]"] == "AI DC 가동률 상승\nAI DC 가동률 80%"  # 검토 label은 그대로 두고 본문을 줄 바꿔 합친다


def test_currency_symbol_in_source_is_a_unit_too():
    allowed = P.numbers("해외 매출 $590.7")
    assert not P.unsupported("해외 매출 $590.7", allowed)
    assert P.unsupported("해외 매출 590.7십억원", allowed)
    assert not P.unsupported("해외 매출 590.7", allowed)  # 단위 없이 쓴 값은 값만 본다


def test_allowed_doc_text_that_is_a_substring_of_the_review_label_is_still_merged():
    # 검토 문구 "클라우드 성장률 180%" 안에 문서 조각 "80%"가 부분 문자열로 들어 있다. 80%도 근거여야 한다
    payload = _evidence_payload(
        {"cite": "[doc:41]", "label": "클라우드 성장률 180%", "source": "IR", "publishedDate": "2026-02-10"},
        {"cite": CLAIM_CITE, "label": "SKT 감가상각비 590.7십억원", "source": "공시", "publishedDate": "2026-03-18"},
    )
    docs = lambda ctx, a, c: [DocChunk(cite="[doc:41]", source_type="IR", published_date=date(2026, 2, 10), text="80%")]
    llm = FakeLLM(_draft(_question(q="클라우드 성장률 80%는 지속 가능한가요?", why="성장률이 80%다", cite=["[doc:41]"])))
    result = _run(llm, docs=docs, payload=payload)
    assert [q["q"] for q in result["questions"]] == ["클라우드 성장률 80%는 지속 가능한가요?"]
    citable = {c["cite"]: c["label"] for c in json.loads(llm.calls[0][1]["content"])["citable"]}
    assert citable["[doc:41]"] == "클라우드 성장률 180%\n80%"


def test_exact_duplicate_of_review_label_is_not_merged_twice():
    llm = FakeLLM(_draft(_question(cite=["[doc:41]"])))
    payload = _evidence_payload({"cite": "[doc:41]", "label": "AI DC 가동률 상승", "source": "IR", "publishedDate": "2026-02-10"})
    _run(llm, docs=lambda ctx, a, c: [], payload=payload)
    citable = {c["cite"]: c["label"] for c in json.loads(llm.calls[0][1]["content"])["citable"]}
    assert citable["[doc:41]"] == "AI DC 가동률 상승"


@pytest.mark.parametrize("text, ok", [
    ("영업이익 -12.9%", True),
    ("영업이익이 12.9% 감소했다", True),
    ("영업이익이 12.9% 줄었다", True),
    ("영업이익이 12.9% 증가했다", False),
    ("영업이익 +12.9%", False),
    ("감가상각비 590.7십억원", True),
    ("감가상각비 590.7조원", False),
    ("감가상각비 590.7달러", False),
    ("감가상각비 590.7십억원으로 늘었다", True),  # 근거에 방향이 없으면 글의 방향은 보지 않는다
    ("감가상각비 590.7 십억원", True),  # 띄어 쓴 아는 단위
    ("감가상각비 590.7 달러", False),  # 띄어 쓴 모르는 단위도 단위다
    ("감가상각비 $590.7", False),  # 앞에 붙은 통화 기호도 단위다
    ("감가상각비 -590.7십억원", False),  # 부호 없는 양수 근거에 명시적 음수
    ("감가상각비 590.7 수준", True),  # 띄어 쓴 수량 표현은 단위가 아니다
    ("영업이익 -12.9% 증가", False),  # 명시 부호와 바로 뒤 증감 표현이 반대
    ("영업이익 -12.9% 감소", True),  # 부호와 증감 표현이 같은 방향
    ("영업이익은 전년보다 증가해 12.9%를 기록했다", False),  # 숫자 앞 증감 표현도 본다
    ("영업이익은 전년보다 감소해 12.9%를 기록했다", True),
    ("매출 증가에도 영업이익은 12.9% 줄었다", True),  # 대조 연결어 앞 절의 증감은 이 숫자의 방향이 아니다
    ("영업이익 -12.9%였지만 매출은 증가했다", True),
    ("감가상각비 590.7  달러", False),  # 연속 공백도 한 칸으로 읽는다
    ("감가상각비 590.7\u00a0\u00a0달러", False),  # 줄바꿈 없는 공백(NBSP)도 같다
    ("감가상각비 590.7  십억원", True),
    ("유가 5배럴", False),  # 단위는 낱말 전체로 비교한다(배럴 ≠ 배)
    ("유가 5배", True),
    ("유가 5배로 늘었다", True),  # 아는 단위 뒤 조사는 단위가 아니다
    ("2026-03-18 공시, 2025Q4 기준", True),  # 기간·날짜 표기는 검사하지 않는다
])
def test_number_direction_and_unit(text, ok):
    citable = {CLAIM_CITE: "영업이익 증감률 1Q26 YoY -12.9 %, 감가상각비 590.7십억원, 유가 5배"}
    allowed = P.numbers(citable[CLAIM_CITE])
    assert P.unsupported(text, allowed) is not ok
    # 질문의 topic·q·why와 리포트의 제목·요지·절이 같은 검사를 쓴다
    kept, checks = P.check_questions([Question(**_question(topic=text, q=f"{text}의 이유는?", why=text))], citable)
    assert (kept[0]["topic"], kept[0]["why"]) == (text, text) if ok else (kept == [] and checks["droppedQuestions"] == 1)
    report, blanked, _ = P.check_report(P.Report(title="제목", summary=text,
                                                  sections=[{"heading": "쟁점", "body": text, "cite": [CLAIM_CITE]}]), citable)
    assert (report["summary"] == text and len(report["sections"]) == 1) is ok


def test_target_direction_label_missing_from_probs_keeps_going():
    class OddModel(FakeModel):
        def __call__(self, inp):
            out = super().__call__(inp)
            tp = out.tuple_prediction.target_price
            tp.direction = tp.direction.model_copy(update={"label": "UP", "probs": {"DOWN": 0.9}})
            return out

    result = _run(FakeLLM(_draft(_question())), OddModel())
    assert result["meta"]["signals"]["targetDirection"] == {"label": "UP", "prob": None}
    assert result["questions"]


def test_all_questions_dropped_fails():
    with pytest.raises(PipelineError, match="근거가 확인된 질문"):
        _run(FakeLLM(_draft(_question(cite=["[made-up]"]))))


def test_chunks_over_cap_keep_most_recent():
    as_of = date(2026, 3, 31)
    chunks = [{"chunk_id": f"c_{i:03d}", "source_type": "NEWS", "published_date": as_of - timedelta(days=i)}
              for i in range(P.MAX_CHUNKS + 10)]
    # 120일 전 문장은 상한 안이지만, 다른 증권사 리포트는 50일 밀려 상한 밖으로 나간다
    chunks.append({"chunk_id": "other", "source_type": "REPORT_OTHER", "published_date": as_of - timedelta(days=120)})
    picked = {c["chunk_id"] for c in P.select_chunks(chunks, as_of)}
    assert len(picked) == P.MAX_CHUNKS
    assert "c_000" in picked and f"c_{P.MAX_CHUNKS:03d}" not in picked
    assert "other" not in picked


def test_focus_cell_outside_review_has_no_cite():
    class DepModel(FakeModel):
        def __call__(self, inp):
            out = super().__call__(inp)
            out.grounding_pointers.cell_pointer.top_cells[0].account = "depreciation"
            return out

    result = _run(FakeLLM(_draft(_question())), DepModel())
    cell = result["meta"]["signals"]["focusCells"][0]
    assert (cell["account"], cell["cite"]) == ("depreciation", None)


def test_report_is_top_level():
    result = _run(FakeLLM(_draft(_question())))
    assert result["report"] == {"title": "AI DC 투자 부담 속 수익성 방어가 관건", "summary": "실적은 기대에 부합했고 매수 관점을 유지한다.",
                                "sections": [{"heading": "감가상각 부담", "body": "감가상각비 590.7십억원이 이어진다.", "cite": [CLAIM_CITE]}]}


def test_report_numbers_and_cites_are_checked():
    report = _report(
        summary="75% 확률로 매수 의견이 유지된다.",  # 근거에 없는 숫자 → 요지 비움
        sections=[
            {"heading": "지어낸 근거", "body": "설명", "cite": ["[made-up]"]},  # 근거를 모두 잃음 → 절 제외
            {"heading": "틀린 숫자", "body": "감가상각비가 700십억원이다.", "cite": [CLAIM_CITE]},  # 근거에 없는 숫자 → 절 제외
            {"heading": "남는 절", "body": "감가상각비 590.7십억원.", "cite": [CLAIM_CITE, "[made-up]"]},
        ])
    result = _run(FakeLLM(_draft(_question(), report=report)))
    r = result["report"]
    assert r["summary"] == "" and [x["heading"] for x in r["sections"]] == ["남는 절"]
    assert r["sections"][0]["cite"] == [CLAIM_CITE]
    assert {"report.summary", "report.sections[0]", "report.sections[1]"} <= set(result["meta"]["blankedTexts"])
    assert result["meta"]["droppedCites"] >= 2


def test_llm_view_strips_probabilities_weights_and_noise():
    llm = FakeLLM(_draft(_question()))
    _run(llm)
    sent_signals = json.loads(llm.calls[0][1]["content"])["signals"]
    assert set(sent_signals) == {"stanceGuide", "focusAngles", "keyThemes", "focusMetrics", "focusEvidence", "scopeNote"}
    assert "prob" not in json.dumps(sent_signals)
    assert "weight" not in json.dumps(sent_signals)
    assert sent_signals["focusAngles"][0]["name"] == "사업부"
    assert sent_signals["keyThemes"] == ["데이터센터"]
    assert sent_signals["focusMetrics"] == [{"name": "영업이익", "period": "2025Q4", "cite": "[op_income:2025Q4]"}]
    assert sent_signals["focusEvidence"][0]["cite"] == "[doc:41]"

    from prediction.signals import llm_view

    cleaned = llm_view({
        "opinion": {"label": "BUY", "prob": 0.75},
        "targetDirection": {"label": "UP", "prob": 0.8},
        "surprise": {"label": "BEAT", "prob": 0.6},
        "evidenceTypes": [],
        "agenda": [{"keyword": "배로", "weight": 0.3}, {"keyword": "A", "weight": 0.2}, {"keyword": "DC", "weight": 0.5}, {"keyword": "dc", "weight": 0.1}],
        "focusCells": [],
        "focusChunks": [],
        "missingInputs": [],
        "warnings": ["내부 텐서 경고"],
    })
    assert cleaned["keyThemes"] == ["DC"]
    assert "scopeNote" not in cleaned
    assert "내부 텐서 경고" not in json.dumps(cleaned, ensure_ascii=False)
    assert "지속 가능성" in cleaned["stanceGuide"]


# ---------- 예측모델 우회(#364)


def _many_docs(n):
    def docs(ctx, allowed, claims):
        return [DocChunk(cite="[doc:41]", source_type="NEWS", published_date=AS_OF - timedelta(days=i), text=f"기사 문장 {i}번")
                for i in range(n)]
    return docs


def _run_limit(llm, model, n, limit):
    return P.run_prediction(CTX, PAYLOAD, predict=model, backend="fake", llm=llm, fin_source=lambda ctx, dv: _rows(),
                            doc_source=_many_docs(n), target=TARGET, bypass_max_chunks=limit)


class NoModel:
    def __call__(self, inp):
        raise AssertionError("우회 경로에서 예측모델을 부르면 안 된다")


def _citable(llm) -> dict[str, str]:
    return {c["cite"]: c["label"] for c in json.loads(llm.calls[0][1]["content"])["citable"]}


def test_bypass_over_limit_skips_model():
    llm = FakeLLM(_draft(_question()))
    result = _run_limit(llm, NoModel(), 10, 5)

    signals = result["meta"]["signals"]
    assert signals["bypass"]["chunks"] > 5 and signals["bypass"]["limit"] == 5
    assert "예측모델 신호" in signals["missingInputs"]
    assert any("예측모델을 거치지 않고" in w for w in result["meta"]["warnings"])
    assert result["questions"] and result["questions"][0]["cite"] == [CLAIM_CITE]
    # LLM에는 빈 신호로 정성 지침만 간다
    view = json.loads(llm.calls[0][1]["content"])["signals"]
    assert view["focusAngles"] == [] and view["focusEvidence"] == [] and "scopeNote" in view
    # 화면용 missingInputs에는 있지만, LLM 지침에는 시스템 용어가 들어가지 않는다
    assert "예측모델" not in view["scopeNote"] and "신호" not in view["scopeNote"]


def test_bypass_citable_includes_every_chunk_past_the_cap():
    llm = FakeLLM(_draft(_question()))
    _run_limit(llm, NoModel(), P.MAX_CHUNKS + 20, P.MAX_CHUNKS)
    assert f"기사 문장 {P.MAX_CHUNKS + 19}번" in _citable(llm)["[doc:41]"]


def test_under_limit_uses_model():
    model = FakeModel()
    result = _run_limit(FakeLLM(_draft(_question())), model, 3, 5)
    assert model.seen is not None
    assert "bypass" not in result["meta"]["signals"]


def test_limit_above_cap_truncates_then_uses_model():
    model = FakeModel()
    result = _run_limit(FakeLLM(_draft(_question())), model, P.MAX_CHUNKS + 10, P.MAX_CHUNKS + 100)
    assert len(model.seen.input_2_chunks) == P.MAX_CHUNKS
    assert any(f"{P.MAX_CHUNKS}개만 모델에" in w for w in result["meta"]["warnings"])


def test_ar_evidence_enters_model_input():
    payload = copy.deepcopy(PAYLOAD)
    payload["review"]["claims"][0]["evidence"].append(
        {"cite": "[doc:42]", "label": "타사 리포트: AI DC 수익화 지연", "source": "AR", "publishedDate": "2026-03-01"})
    model = FakeModel()
    _run(FakeLLM(_draft(_question())), model, payload=payload)
    assert any(c.source_type == "REPORT_OTHER" and c.text == "타사 리포트: AI DC 수익화 지연"
               for c in model.seen.input_2_chunks)


def test_ir_table_row_values_reach_the_llm_and_same_label_rows_are_kept():
    def docs(ctx, allowed, claims):
        row = dict(cite="[doc:41]", source_type="IR_TABLE", published_date=date(2026, 2, 10), text="3Q24")
        return [DocChunk(**row, values=["54.0"]), DocChunk(**row, values=["1,234"])]

    model, llm = FakeModel(), FakeLLM(_draft(_question()))
    _run(llm, model, docs=docs)
    rows = [c for c in model.seen.input_2_chunks if c.source_type == "IR_TABLE"]
    assert [r.values for r in rows] == [["54.0"], ["1,234"]]
    cited = _citable(llm)["[doc:41]"]
    assert "3Q24 54.0" in cited and "3Q24 1,234" in cited


def test_bypass_keeps_only_most_recent_llm_max_chunks():
    llm = FakeLLM(_draft(_question()))
    result = _run_limit(llm, NoModel(), P.LLM_MAX_CHUNKS + 5, P.MAX_CHUNKS)
    cited = _citable(llm)["[doc:41]"]
    # 주장 근거 문장 1개가 한 자리를 차지하므로 기사는 최근 399개(0~398번)만 남는다
    assert f"기사 문장 {P.LLM_MAX_CHUNKS - 2}번" in cited and f"기사 문장 {P.LLM_MAX_CHUNKS - 1}번" not in cited
    assert result["meta"]["signals"]["bypass"]["chunks"] == P.LLM_MAX_CHUNKS + 6  # 자르기 전 후보 수
    assert any(f"{P.LLM_MAX_CHUNKS}개만 LLM에" in w for w in result["meta"]["warnings"])


def test_ir_table_numbers_are_bound_to_their_quarter_and_unit():
    """리뷰 #403 Major 1: 다른 분기 값을 쓴 질문은 빠지고, 단위까지 정확히 쓴 질문은 남는다."""
    from prediction.sources import table_chunks

    table = {"doc_type": "IR", "published_date": "2026-02-10", "cite": "[doc:41]",
             "row_labels": ["", "매출", "영업이익", "(단위: 억원)"],
             "rows": [["", "4Q24", "4Q25"], ["매출", "44,000", "45,100"], ["영업이익", "2,400", ""], ["(단위: 억원)", "", ""]]}
    wrong = _question(topic="수익성", q="4Q25 영업이익 2,400억원의 지속 가능성은?", why="", cite=["[doc:41]"])
    right = _question(topic="외형 성장", q="4Q25 매출 45,100억원 성장의 동인은?", why="", cite=["[doc:41]"])
    llm = FakeLLM(_draft(wrong, right))
    result = P.run_prediction(
        CTX, PAYLOAD, predict=NoModel(), backend="fake", llm=llm, fin_source=lambda ctx, dv: _rows(),
        doc_source=lambda ctx, allowed, claims: table_chunks(table), target=TARGET, bypass_max_chunks=1)
    assert [q["q"] for q in result["questions"]] == [right["q"]]
    assert result["meta"]["droppedQuestions"] == 1


@pytest.mark.parametrize("text, ok", [
    ("4Q25 매출 45,100억원", True),
    ("2025년 4분기 매출 45,100억원", True),  # 붙어 있는 연도·분기는 하나로 읽는다
    ("매출 45,100억원", True),  # 글에 기간이 없으면 기간은 보지 않는다
    ("4Q24 매출 45,100억원", False),
    ("2024년 4분기 매출 45,100억원", False),
    ("4Q24 대비 4Q25 매출 45,100억원", True),  # 숫자 바로 앞 기간을 본다
    ("4Q25 영업이익 2,400억원", False),
])
def test_number_period_must_match_when_both_sides_have_one(text, ok):
    allowed = P.numbers("영업이익 4Q24 2,400억원, 매출 4Q24 44,000억원, 4Q25 45,100억원")
    assert P.unsupported(text, allowed) is not ok


def test_retrieval_header_row_cannot_support_an_amount():
    """리뷰 #403 Major 1: 머리 행 연도(2025)로 표에 없는 "2025억원"을 쓴 질문은 빠진다."""
    from prediction.sources import table_chunks

    rows = [["구분", "2025"], ["AI 데이터센터", "3,500"]]
    table = {"doc_type": "IR", "published_date": "2026-02-10", "cite": "[doc:41]", "unit": "억원",
             "row_labels": [r[0] for r in rows], "rows": rows,
             "cells": [{"r": r, "c": c, "col_path": [rows[0][c]], "unit": "억원", "period": "2025",
                        "value": float(t.replace(",", "")) if r and c else None}
                       for r, row in enumerate(rows) for c, t in enumerate(row)]}
    wrong = _question(topic="사업 구성", q="사업별 매출 2025억원의 구성은?", why="", cite=["[doc:41]"])
    right = _question(topic="AI DC", q="2025년 AI 데이터센터 매출 3,500억원의 성장 동인은?", why="", cite=["[doc:41]"])
    result = P.run_prediction(
        CTX, PAYLOAD, predict=NoModel(), backend="fake", llm=FakeLLM(_draft(wrong, right)), fin_source=lambda ctx, dv: _rows(),
        doc_source=lambda ctx, allowed, claims: table_chunks(table), target=TARGET, bypass_max_chunks=1)
    assert [q["q"] for q in result["questions"]] == [right["q"]]


@pytest.mark.parametrize("q, kept", [
    ("4Q25 영업이익 2,400억원의 지속 가능성은?", False),  # 기간이 숫자 앞
    ("영업이익 2,400억원을 기록한 4Q25의 성장 요인은?", False),  # 기간이 숫자 뒤(리뷰 #403 Major 2)
    ("영업이익 2,400억원(4Q25)의 지속 가능성은?", False),
    ("4Q24 영업이익 2,400억원의 지속 가능성은?", True),
    ("영업이익 2,400억원을 기록한 4Q24의 수익성은?", True),
    ("영업이익 2,400억원, 4Q25 매출 45,100억원의 관계는?", True),  # 쉼표 건너 기간은 다른 숫자의 것
])
def test_quarter_mismatch_is_caught_before_or_after_the_amount(q, kept):
    from prediction.sources import table_chunks

    table = {"doc_type": "IR", "published_date": "2026-02-10", "cite": "[doc:41]",
             "row_labels": ["", "매출", "영업이익", "(단위: 억원)"],
             "rows": [["", "4Q24", "4Q25"], ["매출", "44,000", "45,100"], ["영업이익", "2,400", ""], ["(단위: 억원)", "", ""]]}
    anchor = _question(topic="외형 성장", q="4Q25 매출 45,100억원 성장의 동인은?", why="", cite=["[doc:41]"])
    probe = _question(topic="수익성", q=q, why="", cite=["[doc:41]"])
    result = P.run_prediction(
        CTX, PAYLOAD, predict=NoModel(), backend="fake", llm=FakeLLM(_draft(anchor, probe)), fin_source=lambda ctx, dv: _rows(),
        doc_source=lambda ctx, allowed, claims: table_chunks(table), target=TARGET, bypass_max_chunks=1)
    assert (q in [x["q"] for x in result["questions"]]) is kept


@pytest.mark.parametrize("text, ok", [
    ("영업이익 2,400억원을 기록한 4Q25", False),
    ("영업이익 2,400억원을 기록한 4Q24", True),
    ("영업이익 2,400억원이지만 4Q25에는", True),  # 대조 연결어 건너 기간은 이 숫자의 것이 아니다
])
def test_number_period_after_the_amount_in_the_same_clause(text, ok):
    allowed = P.numbers("영업이익 4Q24 2,400억원")
    assert P.unsupported(text, allowed) is not ok


def test_joined_citable_pieces_do_not_lend_their_period():
    """같은 cite의 근거를 이을 때 뒤 근거의 기간이 앞 근거의 숫자에 붙지 않는다."""
    allowed = P.numbers("SKT 감가상각비 590.7십억원\n감가상각비 2025Q4 3467.1십억원")
    assert not P.unsupported("2025년 3분기 감가상각비 590.7십억원", allowed)


@pytest.mark.parametrize("text", ["통신 3사의 경쟁 영향은?", "업계 1위 지위가 유지되나?", "5G 전환 효과는?",
                                  "FY26 투자 계획은?", "1H25 집행 속도는?"])
def test_expressions_that_are_not_values_pass_the_check(text):
    kept, checks = P.check_questions([Question(**_question(q=text, why=""))], {CLAIM_CITE: "마케팅비가 늘었다"})
    assert len(kept) == 1 and checks["blankedTexts"] == []


@pytest.mark.parametrize("text", ["3위안 환율 영향은?", "5GW 증설 계획은?", "3사업부 재편은?", "점유율 3%의 의미는?",
                                  "FY26 영업이익 2,400억원은?"])
def test_values_are_still_checked(text):
    citable = {CLAIM_CITE: "영업이익 4Q24 2,400억원"}
    kept, checks = P.check_questions([Question(**_question(q=text, why=""))], citable)
    assert kept == [] and checks["droppedQuestions"] == 1


def _rewrite(*questions, **kw) -> dict:
    return {"questions": list(questions), **kw}


def test_failed_question_is_rewritten_once_and_rechecked():
    bad = _question(q="감가상각비 999.9십억원의 이유는?")
    good = _question(q="감가상각비 590.7십억원의 이유는?")
    llm = FakeLLM(_draft(_question(topic="유지"), bad), _rewrite(good))
    result = _run(llm)
    assert [q["q"] for q in result["questions"]][1] == good["q"]
    assert result["questions"][0]["topic"] == "유지"
    assert result["meta"]["droppedQuestions"] == 0
    assert len(llm.calls) == 2 and "999.9" in llm.calls[1][-1]["content"]
    assert "AI DC 감가상각 부담은" not in llm.calls[1][-1]["content"]


@pytest.mark.parametrize("second", [
    _rewrite(_question(q="감가상각비 888.8십억원의 이유는?")),
    _rewrite(_question(), _question()),
    {"bad": 1},
])
def test_unusable_rewrite_keeps_the_old_behaviour(second):
    llm = FakeLLM(_draft(_question(), _question(q="감가상각비 999.9십억원의 이유는?")), second)
    result = _run(llm)
    assert len(result["questions"]) == 1 and result["meta"]["droppedQuestions"] == 1
    assert len(llm.calls) == 2


def test_rewrite_can_rescue_a_job_with_no_valid_question():
    llm = FakeLLM(_draft(_question(cite=["[none]"])), _rewrite(_question()))
    assert len(_run(llm)["questions"]) == 1


def test_slow_first_answer_skips_the_rewrite(monkeypatch):
    monkeypatch.setattr(P, "REWRITE_AFTER_AT_MOST_SECONDS", -1.0)
    llm = FakeLLM(_draft(_question(), _question(q="감가상각비 999.9십억원의 이유는?")))
    assert _run(llm)["meta"]["droppedQuestions"] == 1
    assert len(llm.calls) == 1


@pytest.mark.parametrize("text,ok", [
    ("2025년 매출액 17099.2십억원은 2024년 17940.6십억원보다 낮았다", True),
    ("2025년 매출액은 17099.2십억원으로 2024년보다 낮다", True),
    ("2025년 매출액 17099.2십억원은 2024년 대비 낮다", True),
    ("2025년 매출액은 17099.2십억원였다", True),
    ("매출액은 17099.2십억원으로 2024년 17940.6십억원보다 낮다", True),
    ("매출액은 17940.6십억원으로 2025년 17940.6십억원이다", False),
    ("2025년 매출액 99999.9십억원보다 낮다", False),
    ("2024년 매출액은 17099.2십억원이다", False),
    ("2025년 매출액 17099.2조원보다 낮다", False),
])
def test_comparison_wording_does_not_hide_or_invent_values(text, ok):
    citable = {CLAIM_CITE: "매출액 2024년 17940.6십억원\n매출액 2025년 17099.2십억원"}
    kept, _ = P.check_questions([Question(**_question(q=text, why=""))], citable)
    assert bool(kept) is ok


@pytest.mark.parametrize("text,ok", [
    ("기타영업외비용이 3Q24 7.8십억원에서 3Q25 141.4십억원으로 늘었다", True),
    ("기타영업외비용이 3Q24 7.8조원에서 늘었다", False),
    ("기타영업외비용이 3Q25 7.8십억원이다", False),
])
def test_arrow_evidence_gives_the_unit_to_both_values(text, ok):
    citable = {CLAIM_CITE: "SKT 기타영업외비용: 3Q24 7.8 → 3Q25 141.4십억원 (+1712.8%)"}
    kept, _ = P.check_questions([Question(**_question(q=text, why=""))], citable)
    assert bool(kept) is ok
