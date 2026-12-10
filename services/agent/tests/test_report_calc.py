"""보고서 계산 블록(#831, ai-contract 2.21 `calc`). 계산과 표기는 코드가 한다."""

import pytest

from report.calc import compute_calc, eok_text


def test_calc_display():
    assert compute_calc("ratio", [530.0, 8400.0]) == (6.3, "6.3%")
    assert compute_calc("diff", [10900.0, 168.0]) == (10732.0, "1조 732억원")
    assert compute_calc("sum", [100.0, 30.5]) == (130.5, "131억원")
    assert compute_calc("growth", [104.2, 100.0]) == (4.2, "+4.2%")


def test_calc_growth_with_negative_base():
    assert compute_calc("growth", [-50.0, -100.0]) == (50.0, "+50.0%")
    assert compute_calc("growth", [-150.0, -100.0]) == (-50.0, "-50.0%")


def test_eok_text():
    assert eok_text(10732.0) == "1조 732억원"
    assert eok_text(10000.0) == "1조원"
    assert eok_text(1234.0) == "1,234억원"
    assert eok_text(590.7) == "591억원"
    assert eok_text(-21234.0) == "-2조 1,234억원"


def test_non_money_unit_is_shown_as_is():
    assert compute_calc("diff", [12.5, 10.0], unit="%") == (2.5, "2.5%p")
    assert compute_calc("sum", [3.0, 4.0], unit="명") == (7.0, "7명")


@pytest.mark.parametrize("op, values", [("ratio", [1.0, 0.0]), ("growth", [1.0, 0.0]), ("diff", [1.0]),
                                        ("ratio", [1.0, 2.0, 3.0]), ("sum", []), ("pow", [1.0, 2.0])])
def test_bad_calc_is_refused(op, values):
    with pytest.raises(ValueError):
        compute_calc(op, values)


def test_eok_text_is_whole_eok_like_the_screen():
    assert eok_text(-7501.9) == "-7,502억원"
    assert eok_text(10732.2) == "1조 732억원"
    assert eok_text(9999.6) == "1조원"
    assert eok_text(-0.4) == "0억원"
