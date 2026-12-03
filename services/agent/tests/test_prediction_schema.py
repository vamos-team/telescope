import pytest
from pydantic import ValidationError

from prediction.schema import PredictionInput, PredictionOutput


def _chunk(cid: str, day: str) -> dict:
    return {"chunk_id": cid, "source_type": "NEWS", "published_date": day, "text": "영업이익 67% 증가"}


def test_sample_input_is_valid(sample_input):
    inp = PredictionInput.model_validate(sample_input)
    assert inp.lever.mode == "EARN_REVIEW"
    assert len(inp.input_1_dashboard.quarters) == 6


def test_rejects_grid_length_mismatch(sample_input):
    sample_input["input_1_dashboard"]["fin_grid"]["revenue"].pop()
    with pytest.raises(ValidationError, match="길이"):
        PredictionInput.model_validate(sample_input)


def test_rejects_missing_account_key(sample_input):
    del sample_input["input_1_dashboard"]["fin_grid"]["sga"]
    with pytest.raises(ValidationError, match="16계정"):
        PredictionInput.model_validate(sample_input)


def test_rejects_chunk_after_as_of_date(sample_input):
    sample_input["input_2_chunks"] = [_chunk("c_01", "2026-11-06")]
    with pytest.raises(ValidationError, match="기준 시점 이후"):
        PredictionInput.model_validate(sample_input)


def test_accepts_chunk_on_as_of_date(sample_input):
    sample_input["input_2_chunks"] = [_chunk("c_01", sample_input["as_of_date"])]
    PredictionInput.model_validate(sample_input)


def test_rejects_duplicate_chunk_id(sample_input):
    sample_input["input_2_chunks"] = [_chunk("c_01", "2026-11-04"), _chunk("c_01", "2026-11-03")]
    with pytest.raises(ValidationError, match="중복"):
        PredictionInput.model_validate(sample_input)


def test_rejects_prelim_and_price_after_as_of_date(sample_input):
    late = {**sample_input, "as_of_date": "2026-11-01"}
    with pytest.raises(ValidationError):
        PredictionInput.model_validate(late)


def test_as_of_date_is_required(sample_input):
    del sample_input["as_of_date"]
    with pytest.raises(ValidationError):
        PredictionInput.model_validate(sample_input)


def test_output_allows_null_for_missing_heads():
    out = PredictionOutput.model_validate(
        {
            "tuple_prediction": {
                "opinion": {"label": "BUY", "probs": {"BUY": 0.9, "HOLD": None, "SELL": None}},
                "target_price": {"predicted_price": None, "predicted_return_pct": None, "base_current_price": 54200},
                "analysis_type": None,
                "agenda_weights": None,
            },
            "grounding_pointers": {
                "cell_pointer": {"top_cells": [], "fin_heatmap_2d": None, "prelim_weights": {}},
                "context_pointer": [],
            },
            "model": {"name": "m", "revision": None, "embed_model": None, "embed_revision": None},
        }
    )
    dumped = out.model_dump()
    assert dumped["tuple_prediction"]["analysis_type"] is None
    assert dumped["tuple_prediction"]["target_price"]["predicted_price"] is None
