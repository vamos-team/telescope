"""D7 백엔드를 실제 가중치로 돌린다. Kanana(약 4GB)·임베더를 받으므로 PREDICTION_D7_TEST=1일 때만 돈다."""

import os

import pytest

from prediction.schema import PredictionOutput

pytestmark = pytest.mark.skipif(os.environ.get("PREDICTION_D7_TEST") != "1", reason="PREDICTION_D7_TEST=1일 때만")


@pytest.fixture(scope="module")
def backend():
    from prediction.d7 import D7Backend

    return D7Backend.load()


def test_d7_predicts_spec_output(backend, sample_input):
    sample_input["input_2_chunks"] = [
        {"chunk_id": "c_01", "source_type": "NEWS", "published_date": "2026-11-04",
         "text": "SK텔레콤 3분기 영업이익 67% 증가…AI 데이터센터 매출 2배로"},
        {"chunk_id": "c_02", "source_type": "IR", "published_date": "2026-11-04",
         "text": "SK브로드밴드 데이터센터 가동률 상승으로 분기 최대 영업이익 달성"},
    ]
    out = backend.predict(sample_input)

    assert isinstance(out, PredictionOutput)
    tp = out.tuple_prediction
    assert set(tp.opinion.probs) == {"BUY", "HOLD", "SELL"} and None not in tp.opinion.probs.values()
    assert tp.agenda_weights and tp.agenda_weights[0].keyword
    assert {p.chunk_id for p in out.grounding_pointers.context_pointer} == {"c_01", "c_02"}
    assert out.model.name == "skala3-telescope/jupeter-kv-injection"
    assert out.model.revision == "8fd5abc29a6626044e18c691146319a2b9a48dcd"
