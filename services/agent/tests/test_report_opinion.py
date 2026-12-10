"""보고서 참고 의견(#831, docs/ai/agent-report.md 5.3). 회사마다 Jupeter를 AUTO 레버 1개로 부르고 금액은 싣지 않는다."""

from __future__ import annotations

from datetime import date
from typing import Any

from analyst.core import AnalystInput
from job_shell.jobs.pipeline import DataVersionScope, JobContext, PipelineError
from prediction.schema import Lever, PredictionOutput
from report.opinion import FAILED_MESSAGE, NO_COMPANY_REASON, NO_DATA_MESSAGE, opinions

CTX = JobContext(job_id="r1", as_of_date=date(2026, 3, 31), allowed_document_version_ids=frozenset(),
                 data_version=DataVersionScope(id=3, duckdb_path="x"))
NO_DV = JobContext(job_id="r1", as_of_date=date(2026, 3, 31), allowed_document_version_ids=frozenset())


def _output() -> PredictionOutput:
    return PredictionOutput.model_validate({
        "tuple_prediction": {
            "opinion": {"label": "BUY", "probs": {"BUY": 0.8, "HOLD": 0.15, "SELL": 0.05}, "non_buy_prob": 0.2},
            "target_price": {"predicted_price": 70000.0, "predicted_return_pct": 12.0, "base_current_price": 52300.0,
                             "direction": {"label": "UP", "probs": {"UP": 0.6, "KEEP": 0.3, "DOWN": 0.1}}},
            "analysis_type": {"label": "EARN_REVIEW", "probs": {"EARN_REVIEW": 1.0}},
            "agenda_weights": [{"keyword": k, "weight": 0.1} for k in ["a", "b", "c", "d", "e", "f"]],
            "evidence_types": {"segment": 0.69},
        },
        "grounding_pointers": {"cell_pointer": {"top_cells": [], "fin_heatmap_2d": None, "prelim_weights": {}},
                               "context_pointer": []},
        "model": {"name": "skala3-telescope/Jupeter-v1.1", "revision": "7d0b3fa", "embed_model": None,
                  "embed_revision": None},
    })


class Fakes:
    def __init__(self, fail: str | None = None):
        self.fail = fail
        self.price: dict[str, Any] | None = {"value": 53500, "unit": "원", "date": "2025-12-30"}
        self.built: list[str] = []
        self.levers: list[list[Lever]] = []

    def build(self, ctx: JobContext, payload: dict[str, Any]) -> AnalystInput:
        self.built.append(payload["company"])
        if payload["company"] == self.fail:
            raise PipelineError("입력을 만들지 못했습니다.")
        return AnalystInput(inp=payload["company"], evidence={}, current_price=self.price,  # type: ignore[arg-type]
                            missing_inputs=["주가 추이"])

    def predict(self, inp: Any, lever_list: list[Lever]) -> list[PredictionOutput]:
        self.levers.append(lever_list)
        return [_output() for _ in lever_list]


def test_auto_lever_once_per_company():
    fakes = Fakes()
    opinions(CTX, {}, ["SKT", "KT"], fakes.build, fakes.predict)

    assert fakes.built == ["SKT", "KT"]
    assert fakes.levers == [[Lever(mode="AUTO")], [Lever(mode="AUTO")]]


def test_ok_box_has_labels_and_agenda_only():
    fakes = Fakes()
    boxes, reason = opinions(CTX, {}, ["SKT"], fakes.build, fakes.predict)

    assert reason is None
    [box] = boxes
    assert set(box) == {"company", "status", "opinion", "targetDirection", "agenda", "model", "message",
                        "currentPrice", "evidenceTypes", "missingInputs"}
    assert box["status"] == "OK"
    assert box["message"] is None
    assert box["opinion"]["label"] == "BUY"
    assert box["targetDirection"]["label"] == "UP"
    assert box["agenda"] == ["a", "b", "c", "d", "e"]
    assert box["model"] == {"name": "skala3-telescope/Jupeter-v1.1", "revision": "7d0b3fa"}
    assert "70000" not in str(box) and "12.0" not in str(box)


def test_no_data_version():
    fakes = Fakes()
    boxes, reason = opinions(NO_DV, {}, ["SKT", "KT"], fakes.build, fakes.predict)

    assert reason is None
    assert [(b["company"], b["status"], b["message"]) for b in boxes] == [
        ("SKT", "NO_DATA_VERSION", NO_DATA_MESSAGE), ("KT", "NO_DATA_VERSION", NO_DATA_MESSAGE)]
    assert fakes.built == [] and fakes.levers == []


def test_one_company_failure_keeps_others():
    fakes = Fakes(fail="KT")
    boxes, _ = opinions(CTX, {}, ["SKT", "KT"], fakes.build, fakes.predict)

    assert [(b["company"], b["status"]) for b in boxes] == [("SKT", "OK"), ("KT", "FAILED")]
    assert boxes[1]["message"] == FAILED_MESSAGE
    assert boxes[1]["opinion"] is None


def test_no_company():
    fakes = Fakes()
    assert opinions(CTX, {}, [], fakes.build, fakes.predict) == ([], NO_COMPANY_REASON)


def test_ok_box_has_price_evidence_types_and_missing_inputs():
    fakes = Fakes()
    [box], _ = opinions(CTX, {}, ["SKT"], fakes.build, fakes.predict)

    assert box["currentPrice"] == {"value": 53500, "unit": "원", "date": "2025-12-30"}
    assert box["evidenceTypes"] == [{"type": "segment", "name": "사업부", "prob": 0.69}]
    assert box["missingInputs"] == ["직전 리포트", "잠정실적", "주가 추이"]


def test_no_price_is_listed_as_missing():
    fakes = Fakes()
    fakes.price = None
    [box], _ = opinions(CTX, {}, ["SKT"], fakes.build, fakes.predict)

    assert box["currentPrice"] is None
    assert box["missingInputs"][0] == "주가"


def test_failed_box_has_empty_new_fields():
    fakes = Fakes(fail="KT")
    boxes, _ = opinions(CTX, {}, ["KT"], fakes.build, fakes.predict)

    assert boxes[0]["status"] == "FAILED"
    assert (boxes[0]["currentPrice"], boxes[0]["evidenceTypes"], boxes[0]["missingInputs"]) == (None, [], [])
