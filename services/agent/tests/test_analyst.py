"""애널리스트 Agent 단위 테스트(docs/ai/agent-analyst-view.md 9장)."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from job_shell.jobs.pipeline import DataVersionScope, JobContext, PipelineError

from analyst.core import AnalystInput, levers
from analyst.pipeline import FALLBACK_WARNING, NO_CITED_WARNING, run_analyst
from analyst.register import register
from analyst.verify import evidence_tables
from prediction.schema import ANGLE_NAMES, PredictionInput, PredictionOutput

TABLE = "[20260318000532:D320000#r5c0]"
DOC = "[doc:41]"
KT_DOC = "[doc:52]"


def _ctx() -> JobContext:
    return JobContext(job_id="job-analyst-1", as_of_date=date(2026, 3, 31),
                      allowed_document_version_ids=frozenset({"41", "52"}),
                      data_version=DataVersionScope(id=3, duckdb_path="duckdb/finance-7.duckdb"))


def _output(agenda: list[str], *, label: str = "BUY", direction: str | None = "KEEP") -> PredictionOutput:
    return PredictionOutput.model_validate({
        "tuple_prediction": {
            "opinion": {"label": label, "probs": {"BUY": 0.8, "HOLD": 0.15, "SELL": 0.05}, "non_buy_prob": 0.2},
            "target_price": {"predicted_price": 70000.0, "predicted_return_pct": 12.0, "base_current_price": 52300.0,
                             "direction": None if direction is None else
                             {"label": direction, "probs": {"UP": 0.2, "KEEP": 0.7, "DOWN": 0.1}}},
            "analysis_type": {"label": "EARN_REVIEW", "probs": {"EARN_REVIEW": 1.0}},
            "agenda_weights": [{"keyword": k, "weight": 0.1} for k in agenda],
            "evidence_types": {"segment": 0.69, "valuation": 0.4, "timing": 0.1, "one_off": 0.05},
        },
        "grounding_pointers": {"cell_pointer": {"top_cells": [], "fin_heatmap_2d": None, "prelim_weights": {}},
                               "context_pointer": [{"chunk_id": "c1", "weight": 1.0}]},
        "model": {"name": "skala3-telescope/Jupeter-v1.1", "revision": "7d0b3fa", "embed_model": None,
                  "embed_revision": None},
    })


class FakePredict:
    def __init__(self, **kw: Any):
        self.kw = kw
        self.levers: list[Any] = []

    def __call__(self, inp: PredictionInput, lever_list: list[Any]) -> list[PredictionOutput]:
        self.levers = lever_list
        outs = [_output(["감가상각비", "B2B", "수익"], **self.kw)]
        outs += [_output([f"{name}쟁점", "으로", "B2B"], **self.kw) for name in ANGLE_NAMES]
        return outs


class FakeLLM:
    def __init__(self, *responses: Any):
        self.responses = list(responses)
        self.calls: list[list[dict[str, str]]] = []

    def __call__(self, messages: list[dict[str, str]], schema: dict[str, Any]) -> Any:
        self.calls.append(messages)
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _input(sample_input: dict, *, price: dict | None = None) -> AnalystInput:
    return AnalystInput(
        inp=PredictionInput.model_validate(sample_input).model_copy(update={"as_of_date": date(2026, 3, 31)}),
        evidence={
            TABLE: {"cite": TABLE, "cardId": "card-t", "company": "SKT", "source": "공시",
                    "publishedDate": "2026-03-18", "text": "SKT 4Q25 감가상각비 590.7억원"},
            DOC: {"cite": DOC, "cardId": "card-d", "company": "SKT", "source": "IR",
                  "publishedDate": "2026-02-10", "text": "B2B 매출이 전년보다 늘었다."},
            KT_DOC: {"cite": KT_DOC, "cardId": "card-k", "company": "KT", "source": "IR",
                     "publishedDate": "2026-02-11", "text": "KT B2B 매출이 늘었다."},
        },
        current_price=price,
        skipped=[{"cardId": "memo-1", "reason": "MEMO_NOT_USED"}],
        used_card_ids=["card-t", "card-d", "card-k"],
    )


def _run(sample_input, llm, *, kind="view", predict=None, price=None):
    return run_analyst(_ctx(), _input(sample_input, price=price), company="SKT", kind=kind,
                       predict_levers=predict or FakePredict(), llm=llm, year=2025 if kind == "insight" else None)


GOOD = {"title": "B2B 성장 속 비용 관리 주목",
        "body": f"SKT에 대해 매수 의견, 목표가 유지 관점을 제시한다. B2B 매출이 전년보다 늘었다 {DOC}. "
                f"SKT 4Q25 감가상각비는 590.7억원이다 {TABLE}."}


def test_runs_nine_levers_and_uses_auto_as_headline(sample_input):
    predict = FakePredict()
    result = _run(sample_input, FakeLLM(GOOD), predict=predict)
    assert len(predict.levers) == 9 and predict.levers[0].angle_weights is None
    assert [lv.angle_weights.index(1.0) for lv in predict.levers[1:]] == list(range(8))
    assert result["agenda"][0] == {"keyword": "감가상각비", "weight": 0.1}
    angles = result["meta"]["angles"]
    assert [a["angle"] for a in angles] == list(ANGLE_NAMES)
    assert angles[1] == {"angle": "segment", "name": "사업부", "agenda": ["segment쟁점", "B2B"]}


def test_view_result_shape(sample_input):
    result = _run(sample_input, FakeLLM(GOOD), price={"value": 52300, "unit": "원", "date": "2026-03-31"})
    assert result["schemaVersion"] == 1 and result["company"] == "SKT"
    assert result["opinion"] == {"label": "BUY", "probs": {"BUY": 0.8, "HOLD": 0.15, "SELL": 0.05}}
    assert result["targetDirection"]["label"] == "KEEP"
    assert [t["name"] for t in result["evidenceTypes"]] == ["사업부", "밸류에이션", "시점"]
    assert result["summary"]["title"] == GOOD["title"]
    assert [c["cite"] for c in result["summary"]["cites"]] == [DOC, TABLE]
    assert result["summary"]["cites"][0] == {"cite": DOC, "cardId": "card-d", "publishedDate": "2026-02-10"}
    assert result["evidenceCardIds"] == ["card-d", "card-t"]
    assert result["meta"]["skippedCards"] == [{"cardId": "memo-1", "reason": "MEMO_NOT_USED"}]
    assert "주가" not in result["meta"]["missingInputs"]
    text = str(result)
    for banned in ("predicted_price", "predicted_return_pct", "base_current_price", "chunk_id", "'c1'"):
        assert banned not in text


def test_insight_result_shape(sample_input):
    result = _run(sample_input, FakeLLM(GOOD), kind="insight")
    assert result["year"] == 2025 and "evidenceCardIds" not in result
    assert all("cardId" not in c for c in result["summary"]["cites"])
    assert result["evidenceTables"] == [{"tableId": "20260318000532:D320000", "rows": [5], "cols": [0]}]
    assert "skippedCards" not in result["meta"]


def test_missing_price_is_null_and_listed(sample_input):
    result = _run(sample_input, FakeLLM(GOOD))
    assert result["currentPrice"] is None and result["meta"]["missingInputs"][0] == "주가"


def test_drops_bad_sentences(sample_input):
    body = (f"매수 의견을 제시한다. 지어낸 근거다 [doc:999]. 매수 확률이 높다. "
            f"감가상각비는 600.0억원이다 {TABLE}. 매출이 3,000억원 늘었다. B2B 매출이 늘었다 {DOC} [doc:999].")
    result = _run(sample_input, FakeLLM({"title": "B2B 주목", "body": body}))
    out = result["summary"]["body"]
    assert "확률" not in out and "600.0" not in out and "3,000" not in out and "999" not in out
    assert out.startswith("매수 의견을 제시한다.") and DOC in out
    assert result["meta"]["droppedCites"] == 2


def test_rewrites_once_when_no_cited_sentence(sample_input):
    bad = {"title": "제목", "body": f"감가상각비는 600.0억원이다 {TABLE}."}
    llm = FakeLLM(bad, GOOD)
    result = _run(sample_input, llm)
    assert len(llm.calls) == 2 and "600.0" in llm.calls[1][-1]["content"]
    assert result["summary"]["cites"]


def test_opinion_only_body_keeps_with_warning(sample_input):
    result = _run(sample_input, FakeLLM({"title": "제목", "body": "매수 의견을 유지한다."}))
    assert result["summary"]["body"] == "매수 의견을 유지한다." and result["summary"]["cites"] == []
    assert NO_CITED_WARNING in result["meta"]["warnings"]


def test_fallback_when_llm_fails(sample_input):
    result = _run(sample_input, FakeLLM(RuntimeError("down")))
    assert result["summary"]["body"] == "투자의견은 매수, 목표가 방향은 유지입니다. 주요 쟁점은 감가상각비, B2B, 수익입니다."
    assert result["summary"]["title"] == "SKT 매수 의견, 감가상각비 주목"
    assert FALLBACK_WARNING in result["meta"]["warnings"]


def test_fallback_when_everything_dropped(sample_input):
    bad = {"title": "제목", "body": "매출이 3,000억원 늘었다."}
    result = _run(sample_input, FakeLLM(bad, bad))
    assert result["summary"]["body"].startswith("투자의견은 매수")
    assert FALLBACK_WARNING in result["meta"]["warnings"]


@pytest.mark.parametrize("title", ["", "4분기 실적 주목", "매수 확률 높음", "가" * 29, f"제목 {DOC}"])
def test_bad_title_replaced(sample_input, title):
    result = _run(sample_input, FakeLLM({**GOOD, "title": title}))
    assert result["summary"]["title"] == "SKT 매수 의견, 감가상각비 주목"


def test_non_buy_label_maps_to_larger(sample_input):
    result = _run(sample_input, FakeLLM(GOOD), predict=FakePredict(label="NON_BUY"))
    assert result["opinion"]["label"] == "HOLD"


def test_missing_direction_fails(sample_input):
    with pytest.raises(PipelineError):
        _run(sample_input, FakeLLM(GOOD), predict=FakePredict(direction=None))


def test_evidence_tables_groups_cells():
    cites = ["[1:A#r1c2]", "[1:A#r3c2]", "[2:B#r0c0]", DOC]
    assert evidence_tables(cites) == [{"tableId": "1:A", "rows": [1, 3], "cols": [2]},
                                      {"tableId": "2:B", "rows": [0], "cols": [0]}]


def test_levers_are_auto_plus_one_hot():
    assert len(levers()) == 9


class _Registry:
    def __init__(self):
        self.got: dict[Any, Any] = {}

    def register(self, job_type, fn):
        self.got[job_type] = fn


def test_register_skips_without_input_builder():
    reg = _Registry()
    assert register(reg, model_client=object(), builders={}) == []
    assert reg.got == {}


def test_register_attaches_with_builder(sample_input):
    from job_shell.jobs.models import JobType

    class Client:
        predict_levers = FakePredict()

    reg = _Registry()
    names = register(reg, Client(), builders={"ANALYST_VIEW": lambda ctx, p: _input(sample_input),
                                              "ANALYST_INSIGHT": lambda ctx, p: _input(sample_input)},
                     llm=FakeLLM(GOOD))
    assert names == ["ANALYST_VIEW", "ANALYST_INSIGHT"]
    result = reg.got[JobType.ANALYST_VIEW](_ctx(), {"company": "SKT"})
    assert result["opinion"]["label"] == "BUY"
    insight = reg.got[JobType.ANALYST_INSIGHT](_ctx(), {"company": "SKT", "year": 2025})
    assert insight["year"] == 2025 and "evidenceCardIds" not in insight


def test_product_terms_are_not_numbers(sample_input):
    body = f"B2B와 5G가 핵심 쟁점이다. B2B 매출이 늘었다 {DOC}."
    result = _run(sample_input, FakeLLM({"title": "B2B·5G 쟁점 주목", "body": body}))
    assert result["summary"]["body"].startswith("B2B와 5G가 핵심 쟁점이다.")
    assert result["summary"]["title"] == "B2B·5G 쟁점 주목"
