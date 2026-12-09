"""Jupeter-v1.1을 실제 가중치로 돌린다. 체크포인트(약 213MB)·임베더를 받으므로 PREDICTION_JUPETER_TEST=1일 때만 돈다."""

import os

import pytest

from model_pins import read_file

pytestmark = pytest.mark.skipif(os.environ.get("PREDICTION_JUPETER_TEST") != "1", reason="PREDICTION_JUPETER_TEST=1일 때만")


@pytest.fixture(scope="module")
def backend():
    from jupeter import JupeterBackend

    return JupeterBackend.load()


def test_jupeter_fills_every_head(backend, sample_input):
    sample_input["input_2_chunks"] = [
        {"chunk_id": "c_01", "source_type": "NEWS", "published_date": "2026-11-04",
         "text": "SK텔레콤 3분기 영업이익 67% 증가…AI 데이터센터 매출 2배로"},
        {"chunk_id": "c_02", "source_type": "IR", "published_date": "2026-11-04",
         "text": "SK브로드밴드 데이터센터 가동률 상승으로 분기 최대 영업이익 달성"},
    ]
    out = backend.predict(sample_input)

    tp = out["tuple_prediction"]
    assert set(tp["opinion"]["probs"]) == {"BUY", "HOLD", "SELL"}
    assert tp["target_price"]["predicted_return_pct"] is not None
    assert tp["agenda_weights"] and tp["agenda_weights"][0]["keyword"]
    assert {p["chunk_id"] for p in out["grounding_pointers"]["context_pointer"]} == {"c_01", "c_02"}
    assert backend.info["revision"] == read_file().revision


def test_predict_levers는_단건_predict와_같은_결과를_레버_순서대로_준다(backend, sample_input):
    sample_input["input_2_chunks"] = [
        {"chunk_id": "c_01", "source_type": "NEWS", "published_date": "2026-11-04",
         "text": "SK텔레콤 3분기 영업이익 67% 증가…AI 데이터센터 매출 2배로"},
        {"chunk_id": "c_02", "source_type": "IR", "published_date": "2026-11-04",
         "text": "SK브로드밴드 데이터센터 가동률 상승으로 분기 최대 영업이익 달성"},
    ]
    levers = [{"mode": "AUTO"}, {"mode": "EARN_REVIEW"}, {"mode": "INITIATION", "angle_weights": [0.2] * 8}]

    batched = backend.predict_levers(sample_input, levers)
    singles = [backend.predict({**sample_input, "lever": lever}) for lever in levers]

    assert batched == singles
