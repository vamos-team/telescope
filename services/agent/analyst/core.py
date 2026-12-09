"""② 모델(레버 9개)과 ③ 신호. docs/ai/agent-analyst-view.md 2~4장."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from job_shell.jobs.pipeline import PipelineError

from prediction.schema import ANGLE_NAMES, Lever, PredictionInput, PredictionOutput
from prediction.signals import EVIDENCE_NAMES, _clean_agenda

PredictLevers = Callable[[PredictionInput, list[Lever]], list[PredictionOutput]]

ANGLE_LABELS = {
    "numbers": "실적 수치", "segment": "사업부", "cause": "원인", "outlook": "전망",
    "valuation": "밸류에이션", "stock_view": "주가 판단", "event": "이벤트", "title_like": "핵심 메시지",
}
OPINION_LABELS = ("BUY", "HOLD", "SELL")
DIRECTION_LABELS = ("UP", "KEEP", "DOWN")
MAX_AGENDA = 8
MAX_EVIDENCE_TYPES = 3
ANGLE_AGENDA = 3
BASE_MISSING = ["직전 리포트", "잠정실적"]
NO_DIRECTION_MESSAGE = "목표가 방향을 만들지 못했습니다."


@dataclass
class AnalystInput:
    inp: PredictionInput
    evidence: dict[str, dict[str, Any]]
    current_price: dict[str, Any] | None = None
    skipped: list[dict[str, str]] = field(default_factory=list)
    used_card_ids: list[str] = field(default_factory=list)
    missing_inputs: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    # 모델 문장 chunk_id → {cite, cardId, text}. 모델 결과의 근거 문장을 카드·cite로 되짚을 때 쓴다
    chunks: dict[str, dict[str, Any]] = field(default_factory=dict)


def levers() -> list[Lever]:
    out = [Lever(mode="AUTO")]
    for i in range(len(ANGLE_NAMES)):
        out.append(Lever(mode="AUTO", angle_weights=[1.0 if j == i else 0.0 for j in range(len(ANGLE_NAMES))]))
    return out


def one_by_one(predict: Callable[[PredictionInput], PredictionOutput]) -> PredictLevers:
    def run(inp: PredictionInput, lever_list: list[Lever]) -> list[PredictionOutput]:
        return [predict(inp.model_copy(update={"lever": lever})) for lever in lever_list]

    return run


def _probs(raw: dict[str, Any] | None, labels: tuple[str, ...]) -> dict[str, float]:
    return {k: float((raw or {}).get(k) or 0.0) for k in labels}


def _opinion(out: PredictionOutput) -> dict[str, Any]:
    op = out.tuple_prediction.opinion
    probs = _probs(op.probs, OPINION_LABELS)
    label = op.label
    if label == "NON_BUY":
        label = "HOLD" if probs["HOLD"] >= probs["SELL"] else "SELL"
    if label not in OPINION_LABELS:
        label = max(OPINION_LABELS, key=lambda k: probs[k])
    return {"label": label, "probs": probs}


def _direction(out: PredictionOutput) -> dict[str, Any]:
    d = out.tuple_prediction.target_price.direction
    if d is None:
        raise PipelineError(NO_DIRECTION_MESSAGE)
    return {"label": d.label, "probs": _probs(d.probs, DIRECTION_LABELS)}


def signals(outputs: list[PredictionOutput]) -> dict[str, Any]:
    auto, angle_outs = outputs[0], outputs[1:]
    tp = auto.tuple_prediction
    agenda = [{"keyword": a.keyword, "weight": round(a.weight, 4)} for a in (tp.agenda_weights or [])[:MAX_AGENDA]]
    types = sorted((tp.evidence_types or {}).items(), key=lambda kv: kv[1], reverse=True)[:MAX_EVIDENCE_TYPES]
    angles = [
        {"angle": name, "name": ANGLE_LABELS[name],
         "agenda": _clean_agenda([a.model_dump() for a in out.tuple_prediction.agenda_weights or []])[:ANGLE_AGENDA]}
        for name, out in zip(ANGLE_NAMES, angle_outs)
    ]
    return {
        "opinion": _opinion(auto),
        "targetDirection": _direction(auto),
        "agenda": agenda,
        "evidenceTypes": [{"type": t, "name": EVIDENCE_NAMES.get(t, t), "prob": round(p, 4)} for t, p in types],
        "angles": angles,
        "model": {"name": auto.model.name, "revision": auto.model.revision},
    }


def run_model(ai: AnalystInput, predict_levers: PredictLevers) -> dict[str, Any]:
    lever_list = levers()
    outputs = predict_levers(ai.inp, lever_list)
    if len(outputs) != len(lever_list):
        raise PipelineError("예측모델 결과가 레버 수와 맞지 않습니다.")
    return signals(outputs)


def missing_inputs(ai: AnalystInput) -> list[str]:
    extra = ["주가"] if ai.current_price is None else []
    return list(dict.fromkeys([*extra, *BASE_MISSING, *ai.missing_inputs]))
