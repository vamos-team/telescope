"""Jupeter-v1.1을 실제 가중치로 돌린다. 체크포인트(약 213MB)·임베더를 받으므로 PREDICTION_JUPETER_TEST=1일 때만 돈다."""

import os

import pytest

from prediction.jupeter import DEFAULT_MODEL_REPO, DEFAULT_MODEL_REVISION
from prediction.schema import PredictionOutput

pytestmark = pytest.mark.skipif(os.environ.get("PREDICTION_JUPETER_TEST") != "1", reason="PREDICTION_JUPETER_TEST=1일 때만")


@pytest.fixture(scope="module")
def backend():
    from prediction.jupeter import JupeterBackend

    # 환경변수와 상관없이 고정 기본 모델을 검사한다
    return JupeterBackend.load(repo=DEFAULT_MODEL_REPO, revision=DEFAULT_MODEL_REVISION)


def test_jupeter_fills_every_head(backend, sample_input):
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
    assert tp.target_price.predicted_return_pct is not None and tp.target_price.predicted_price is not None
    assert tp.analysis_type is not None
    assert tp.agenda_weights and tp.agenda_weights[0].keyword
    cells = out.grounding_pointers.cell_pointer
    assert cells.fin_heatmap_2d is not None
    assert all(c.period for c in cells.top_cells)
    assert {p.chunk_id for p in out.grounding_pointers.context_pointer} == {"c_01", "c_02"}
    assert (out.model.name, out.model.revision) == (DEFAULT_MODEL_REPO, DEFAULT_MODEL_REVISION)
