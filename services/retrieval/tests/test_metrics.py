"""재무 지표 조회(api-spec 4.4)."""
from datetime import date

import pytest

from errors import InvalidQuery
from stores.duckdb.metrics import query_metrics
from tests.conftest import VERSION


def _by(result, metric, company="SKT", basis="consolidated"):
    return {v["period"]: v for v in result["values"]
            if (v["metric"], v["company"], v["basis"]) == (metric, company, basis)}


def test_quarter_values_and_q4_derived(cur) -> None:
    rev = _by(query_metrics(cur, companies=["SKT"], metrics=["rev"]), "rev")
    assert rev["2025Q3"]["value"] == 4300 and rev["2025Q3"]["tableId"] == "20251114000001:D320000"
    assert rev["2026Q1"]["value"] == 4400
    q4 = rev["2025Q4"]
    assert q4["value"] == 17000 - 12700 and q4["tableId"] is None
    assert q4["derived"]["op"] == "subtract"
    assert [(i["role"], i["tableId"], i["value"]) for i in q4["derived"]["inputs"]] == [
        ("annual", "20260318000001:D320000", 17000), ("ytd_q3", "20251114000001:D320000", 12700)]


def test_own_filing_preferred_and_comparatives_fill_older_periods(cur) -> None:
    rev = _by(query_metrics(cur, companies=["SKT"], metrics=["rev"]), "rev")
    assert rev["2025"]["tableId"] == "20260318000001:D320000"
    assert rev["2024"]["value"] == 16000              # 2025 사업보고서의 전기 열
    assert rev["2025Q1"]["value"] == 4100             # 2026 1분기보고서의 전기 열


def test_stock_metric_is_read_not_derived(cur) -> None:
    assets = _by(query_metrics(cur, companies=["SKT"], metrics=["A"]), "A")
    assert assets["2025"]["value"] == 30000 and "derived" not in assets["2025"]
    assert all("Q" not in p for p in assets)          # 잔액 지표는 연간만


def test_separate_basis_only_for_listed_company(cur) -> None:
    result = query_metrics(cur, companies=["SKT", "KT"], metrics=["rev"])
    assert _by(result, "rev", "SKT", "separate")["2025"]["value"] == 12000
    assert _by(result, "rev", "KT", "separate") == {}


def test_company_specific_concept_for_kt_capex(cur) -> None:
    capex = _by(query_metrics(cur, companies=["KT"], metrics=["capex"]), "capex", "KT")
    assert capex["2025"]["value"] == 3596
    assert capex["2025"]["conceptId"].startswith("entity00190321_AcquisitionOfIntangibleAsset")
    assert capex["2025"]["tableId"] == "20260320000001:D520000"


def test_missing_reasons(cur) -> None:
    result = query_metrics(cur, companies=["SKT", "KT"], metrics=["rev", "A", "dps"])
    missing = {(m["metric"], m["company"], m["period"]): m["reason"] for m in result["missing"]}
    assert missing[("rev", "KT", "2025Q3")] == "not_loaded"      # KT 3분기보고서가 적재되지 않음
    assert missing[("A", "KT", "2025")] == "no_concept"          # 공시는 있지만 개념이 없음
    assert missing[("dps", "SKT", "2025")] == "not_in_xbrl"


def test_period_range_and_as_of(cur) -> None:
    rev = _by(query_metrics(cur, companies=["SKT"], metrics=["rev"], period_from="2025Q3", period_to="2025"), "rev")
    assert sorted(rev) == ["2025", "2025Q3", "2025Q4"]
    before = _by(query_metrics(cur, companies=["SKT"], metrics=["rev"], as_of=date(2026, 3, 31)), "rev")
    assert "2026Q1" not in before and "2025Q4" in before          # 1분기보고서(5/15)는 아직 없음


@pytest.mark.parametrize("kw", [{"companies": ["XYZ"]}, {"metrics": ["nope"]}, {"period_from": "2025-03"}])
def test_invalid_query(cur, kw) -> None:
    with pytest.raises(InvalidQuery):
        query_metrics(cur, **kw)


def test_http_metrics_endpoint(api) -> None:
    res = api.post("/internal/v1/financials/metrics",
                   json={"dataVersion": VERSION, "companies": ["SKT"], "metrics": ["rev"], "from": "2025", "to": "2025"})
    assert res.status_code == 200
    body = res.json()
    assert {v["period"] for v in body["values"]} == {"2025", "2025Q1", "2025Q3", "2025Q4"}
    assert body["dataset"]["dataVersionId"] == 1
    bad = api.post("/internal/v1/financials/metrics", json={"dataVersion": VERSION, "metrics": ["nope"]})
    assert (bad.status_code, bad.json()["code"]) == (422, "INVALID_QUERY")


def test_default_companies_are_all_four(cur) -> None:
    result = query_metrics(cur, metrics=["rev"])
    companies = {v["company"] for v in result["values"]} | {m["company"] for m in result["missing"]}
    assert companies == {"SKT", "KT", "LGU+", "SK브로드밴드"}


def test_duplicate_companies_and_metrics_are_queried_once(cur) -> None:
    once = query_metrics(cur, companies=["SKT"], metrics=["rev"])
    twice = query_metrics(cur, companies=["SKT", "00159023", "SKT"], metrics=["rev", "rev"])
    assert twice["values"] == once["values"] and twice["missing"] == once["missing"]


def test_pick_prefers_own_filing_before_concept_order() -> None:
    """한 기간 값은 자기 기간 공시가 먼저다. 4분기 계산(_q4)과 같은 순서."""
    from stores.duckdb.metrics import _Fact, _pick
    end = date(2025, 12, 31)
    own = _Fact("20260318000001", "00159023", "11011", end, "second", "duration", date(2025, 1, 1), end, 1, "c")
    other = _Fact("20270318000001", "00159023", "11011", date(2026, 12, 31), "first", "duration",
                  date(2025, 1, 1), end, 2, "c")
    assert _pick([(other, "other"), (own, "own")], ("first", "second"))[0] is own
