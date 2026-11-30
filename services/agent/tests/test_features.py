"""변환기가 학습 텐서를 재현하는지 확인한다. 기대값은 float16 저장본이라 0.005까지 허용한다."""

from datetime import date

import numpy as np
import pytest

from prediction import features as F
from prediction.schema import FIN_ACCOUNTS, Chunk, PredictionInput

TOL = 5e-3


def _close(got: np.ndarray, want: list) -> None:
    np.testing.assert_allclose(np.asarray(got, np.float64), np.asarray(want, np.float64), atol=TOL, rtol=0)


def test_fin_matches_training_tensor(sample_input, expected):
    inp = PredictionInput.model_validate(sample_input)
    fin = F.build_fin(inp.input_1_dashboard)
    _close(fin.x, expected["x_fin"])
    np.testing.assert_array_equal(fin.mask, np.asarray(expected["x_fin_mask"]))
    np.testing.assert_array_equal(fin.sign, np.asarray(expected["x_fin_sign"]))
    assert fin.warnings == []


def test_prelim_matches_training_tensor(sample_input, expected):
    inp = PredictionInput.model_validate(sample_input)
    x, mask, sign = F.build_prelim(inp.input_1_dashboard.prelim, inp.as_of_date)
    _close(x, expected["x_prelim"])
    np.testing.assert_array_equal(mask, np.asarray(expected["x_prelim_mask"]))
    np.testing.assert_array_equal(sign, np.asarray(expected["x_prelim_sign"]))


def test_price_matches_training_tensor(sample_input, expected):
    inp = PredictionInput.model_validate(sample_input)
    x, mask, prev_op = F.build_price(inp.price_history, inp.prev_report, inp.as_of_date)
    _close(x, expected["x_price"])
    np.testing.assert_array_equal(mask, np.asarray(expected["x_price_mask"]))
    assert prev_op == 1


def test_price_ignores_close_on_as_of_date(sample_input):
    inp = PredictionInput.model_validate(sample_input)
    base = F.build_price(inp.price_history, inp.prev_report, inp.as_of_date)[0]
    assert sample_input["price_history"]["stock"][-1]["date"] == sample_input["as_of_date"]
    sample_input["price_history"]["stock"][-1]["close"] *= 2
    sample_input["price_history"]["kospi"][-1]["close"] *= 2
    changed = PredictionInput.model_validate(sample_input)
    np.testing.assert_array_equal(F.build_price(changed.price_history, changed.prev_report, changed.as_of_date)[0], base)


def test_price_without_history_is_masked():
    x, mask, prev_op = F.build_price(None, None, date(2026, 8, 6))
    assert mask[:11].sum() == 0 and x.sum() == 0 and prev_op == 0
    # has_prev_tp는 '없음(0)'이 유효한 값이다
    assert mask[11] == 1


def _dash(quarters, is_ytd, revenue, op_income):
    grid = {a: [None] * len(quarters) for a in FIN_ACCOUNTS}
    grid["revenue"], grid["op_income"] = revenue, op_income
    payload = {
        "stock_code": "000000", "stock_name": "가나다", "as_of_date": "2026-08-06",
        "input_1_dashboard": {"quarters": quarters, "is_ytd": is_ytd, "fin_grid": grid},
    }
    return PredictionInput.model_validate(payload).input_1_dashboard


def test_quarter_values_are_converted_to_ytd():
    q = ["2026Q1", "2026Q2"]
    discrete = F.build_fin(_dash(q, [False, False], [100e8, 110e8], [10e8, 12e8]))
    ytd = F.build_fin(_dash(q, [True, True], [100e8, 210e8], [10e8, 22e8]))
    np.testing.assert_array_equal(discrete.x, ytd.x)
    np.testing.assert_array_equal(discrete.mask, ytd.mask)
    assert discrete.x[-1, 0, 5] == 0.5 and discrete.warnings == []


def test_quarter_value_without_earlier_quarter_warns():
    fin = F.build_fin(_dash(["2026Q2"], [False], [110e8], [12e8]))
    assert fin.x[-1, 0, 5] == 1.0
    assert len(fin.warnings) == 1 and "2026Q2" in fin.warnings[0]


def test_four_quarters_leave_yoy_masked():
    q = ["2025Q3", "2025Q4", "2026Q1", "2026Q2"]
    fin = F.build_fin(_dash(q, [True] * 4, [300e8, 400e8, 100e8, 210e8], [30e8, 40e8, 10e8, 22e8]))
    assert fin.mask[:, :, 1].sum() == 0  # YoY
    # 유효 표시 칸(5)은 값이 0이어도 마스크가 1이다(학습 텐서와 같은 규칙)
    assert fin.mask[-4:, 0, 0].sum() == 4 and fin.mask[:-4, :, :5].sum() == 0


def test_eight_quarters_fill_yoy_for_latest_four():
    q = ["2024Q3", "2024Q4", "2025Q1", "2025Q2", "2025Q3", "2025Q4", "2026Q1", "2026Q2"]
    fin = F.build_fin(_dash(q, [True] * 8, [100e8 * (i + 1) for i in range(8)], [10e8] * 8))
    assert fin.mask[-4:, 0, 1].sum() == 4
    assert fin.x[-1, 0, 1] == pytest.approx((800 - 400) / 400)


def test_lever_auto_and_explicit():
    from prediction.schema import Lever

    trig, angle = F.build_lever(Lever())
    assert trig == 0 and angle.tolist() == [0.0] * 8 + [1.0]
    trig, angle = F.build_lever(Lever(mode="STRATEGY_OTHER", angle_weights=[0.6, 0.1, 0.1, 0.05, 0.05, 0.05, 0.0, 0.05]))
    assert trig == 5 and angle[8] == 0.0 and angle[0] == pytest.approx(0.6)


def test_select_chunks_caps_by_recency_and_demotes_other_brokers():
    as_of = date(2026, 8, 6)
    news = [Chunk(chunk_id=f"n{i}", source_type="NEWS", published_date=date(2026, 7, 1), text="뉴스") for i in range(90)]
    other = [Chunk(chunk_id=f"o{i}", source_type="REPORT_OTHER", published_date=date(2026, 8, 5), text="리포트") for i in range(10)]
    picked = F.select_chunks(other + news, as_of)
    ids = [c.chunk_id for c in picked]
    assert len(ids) == 96
    # 다른 증권사 리포트는 하루 전이어도 50일 밀려 36일 전 뉴스보다 뒤다
    assert ids[:90] == [f"n{i}" for i in range(90)] and ids[90:] == [f"o{i}" for i in range(6)]
    assert F.select_chunks(news, as_of) == news
