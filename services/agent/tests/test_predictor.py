"""출력 조립을 작은 무작위 모델로 확인한다. 체크포인트와 네트워크를 쓰지 않는다."""

import numpy as np
import pytest
import torch

from prediction.htca.model import HTCAModel
from prediction.predictor import Checkpoint, Predictor
from prediction.schema import EVIDENCE_TYPES, FIN_ACCOUNTS, PRELIM_METRICS, ModelInfo


@pytest.fixture(scope="module")
def predictor() -> Predictor:
    torch.manual_seed(0)
    edges = np.linspace(-5, 5, 17, dtype=np.float32)
    bins = {
        "amt_bins": edges, "pct_bins": edges, "share_bins": edges, "share_diff_bins": edges,
        "price_bins": np.tile(edges, (12, 1)),
    }
    model = HTCAModel(
        ple_bins=bins, n_brokers=3, n_induties=3,
        d_model=32, d_num=16, n_heads=4, n_fin_layers=1, n_ctx_layers=1, n_layers=1,
    ).eval()

    def embed(texts: list[str]) -> np.ndarray:
        rng = np.random.default_rng(len(texts))
        e = rng.standard_normal((len(texts), 768)).astype(np.float32)
        return e / np.linalg.norm(e, axis=1, keepdims=True)

    ck = Checkpoint(model, {"UNK": 1, "18": 2}, {"UNK": 1, "612": 2}, nb_threshold=0.9)
    info = ModelInfo(name="tiny", revision=None, embed_model=None, embed_revision=None)
    return Predictor(ck, embed, info, torch.device("cpu"))


def _chunks(n: int) -> list[dict]:
    return [
        {"chunk_id": f"c_{i:03d}", "source_type": "IR" if i % 2 else "NEWS", "published_date": "2026-11-04",
         "text": f"동사 영업이익 {i}% 증가"}
        for i in range(n)
    ]


def test_output_shape_and_null_fields(predictor, sample_input):
    sample_input["input_2_chunks"] = _chunks(3)
    out = predictor.predict(sample_input)
    tp = out.tuple_prediction
    assert tp.target_price.predicted_price is None and tp.target_price.predicted_return_pct is None
    assert tp.analysis_type is None and tp.agenda_weights is None
    assert out.grounding_pointers.cell_pointer.fin_heatmap_2d is None
    assert tp.opinion.probs["HOLD"] is None and tp.opinion.probs["SELL"] is None
    assert tp.opinion.probs["BUY"] == pytest.approx(1 - tp.opinion.non_buy_prob)
    assert tp.opinion.label in ("BUY", "NON_BUY")
    assert sum(tp.target_price.direction.probs.values()) == pytest.approx(1, abs=1e-5)
    assert sum(tp.surprise.probs.values()) == pytest.approx(1, abs=1e-5)
    assert list(tp.evidence_types) == list(EVIDENCE_TYPES)
    assert out.model.warnings == []


def test_pointer_weights_sum_to_one(predictor, sample_input):
    sample_input["input_2_chunks"] = _chunks(3)
    out = predictor.predict(sample_input)
    cp = out.grounding_pointers.cell_pointer
    assert list(cp.account_weights) == list(FIN_ACCOUNTS) and list(cp.prelim_weights) == list(PRELIM_METRICS)
    assert sum(cp.account_weights.values()) + sum(cp.prelim_weights.values()) == pytest.approx(1, abs=1e-4)
    assert len(cp.top_cells) <= 5
    assert all(c.period is None for c in cp.top_cells if c.table == "fin_grid")
    assert all(c.period == "2026Q3" for c in cp.top_cells if c.table == "prelim")
    ctx = out.grounding_pointers.context_pointer
    assert {c.chunk_id for c in ctx} == {"c_000", "c_001", "c_002"}
    assert sum(c.weight for c in ctx) == pytest.approx(1, abs=1e-4)


def test_chunk_cap_keeps_ids_aligned(predictor, sample_input):
    sample_input["input_2_chunks"] = _chunks(120)
    out = predictor.predict(sample_input)
    ctx = out.grounding_pointers.context_pointer
    assert len(ctx) == 96
    assert {c.chunk_id for c in ctx} == {f"c_{i:03d}" for i in range(96)}
    assert any("120개 중 96개" in w for w in out.model.warnings)


def test_no_chunks_and_missing_anchor_warn(predictor, sample_input):
    sample_input["price_history"] = None
    sample_input["prev_report"] = None
    out = predictor.predict(sample_input)
    assert out.grounding_pointers.context_pointer == []
    assert len(out.model.warnings) == 2


def test_lever_changes_condition_inputs(predictor, sample_input):
    batch, _, _ = predictor.build_batch(predictor_input(sample_input))
    assert int(batch["trig_id"]) == 1 and int(batch["broker_id"]) == 2 and int(batch["induty_id"]) == 2
    sample_input["lever"] = {"mode": "AUTO", "angle_weights": None}
    sample_input["induty_code"] = "99999"
    batch, _, _ = predictor.build_batch(predictor_input(sample_input))
    assert int(batch["trig_id"]) == 0 and int(batch["broker_id"]) == 0 and int(batch["induty_id"]) == 1


def predictor_input(payload: dict):
    from prediction.schema import PredictionInput

    return PredictionInput.model_validate(payload)
