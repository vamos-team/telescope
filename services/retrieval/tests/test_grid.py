"""agent용 재무 격자(docs/ai/api-spec.md 3.2)."""
from datetime import date

import pytest

from errors import InvalidQuery
from stores.duckdb.grid import ACCOUNTS, query_grid
from stores.duckdb.metrics import query_metrics


def _cells(result, account):
    return {r["quarter"]: r for r in result["rows"] if r["account"] == account}


def test_cumulative_values_with_cite_and_filing_date(cur) -> None:
    rev = _cells(query_grid(cur, "00159023", ["revenue"]), "revenue")
    assert list(rev) == ["2025Q3", "2025Q4", "2026Q1"]
    assert rev["2025Q3"] | {} == {
        "quarter": "2025Q3", "period_end": "2025-09-30", "account": "revenue", "period_type": "ytd",
        "value": 12700, "concept": "ifrs-full_Revenue", "rcept_no": "20251114000001", "rcept_date": "2025-11-14",
        "cite": "[20251114000001:D320000#r0c1]"}
    assert rev["2025Q4"]["value"] == 17000          # 4분기 누적 = 사업보고서 연간
    assert rev["2026Q1"]["value"] == 4400


def test_quarter_values_match_screen_metrics(cur) -> None:
    grid = _cells(query_grid(cur, "00159023", ["revenue"], cumulative=False), "revenue")
    screen = {v["period"]: v["value"] for v in query_metrics(cur, companies=["SKT"], metrics=["rev"])["values"]
              if v["basis"] == "consolidated" and "Q" in v["period"]}
    assert {q: r["value"] for q, r in grid.items()} == {q: screen[q] for q in grid}
    q4 = grid["2025Q4"]
    assert q4["value"] == 17000 - 12700 and q4["cite"] is None and q4["period_type"] == "quarter"
    assert [i["cite"] for i in q4["derived"]["inputs"]] == ["[20260318000001:D320000#r0c0]",
                                                            "[20251114000001:D320000#r0c1]"]


def test_stock_account_is_quarter_end_value(cur) -> None:
    assets = _cells(query_grid(cur, "00159023", ["total_assets"]), "total_assets")
    assert {q: r["value"] for q, r in assets.items()} == {"2025Q3": 29500, "2025Q4": 30000, "2026Q1": 31000}
    assert assets["2025Q4"]["period_type"] == "instant" and assets["2025Q4"]["cite"].startswith("[20260318000001:D210000#")


def test_as_of_and_max_quarters(cur) -> None:
    r = query_grid(cur, "00159023", ["revenue"], as_of=date(2026, 3, 31), max_quarters=1)
    assert r["quarters"] == ["2025Q4"]


def test_missing_cell_is_null_not_zero(cur) -> None:
    cogs = _cells(query_grid(cur, "00159023", ["cogs"]), "cogs")
    assert all(r["value"] is None and r["cite"] is None for r in cogs.values())


def test_company_concept_for_kt_capex(cur) -> None:
    capex = _cells(query_grid(cur, "KT", ["capex"]), "capex")
    assert capex["2025Q4"]["value"] == 3596
    assert capex["2025Q4"]["concept"].startswith("entity00190321_")


def test_all_accounts_by_default(cur) -> None:
    r = query_grid(cur, "00159023")
    assert {x["account"] for x in r["rows"]} == set(ACCOUNTS)


@pytest.mark.parametrize("kw", [{"corp_code": "XYZ"}, {"accounts": ["sales"]}, {"basis": "both"},
                                {"max_quarters": 0}])
def test_invalid(cur, kw) -> None:
    with pytest.raises(InvalidQuery):
        query_grid(cur, **({"corp_code": "00159023"} | kw))


def _fact(concept: str, value: float, rcept_no: str) -> "_Fact":
    from stores.duckdb.metrics import _Fact
    end = date(2025, 12, 31)
    return _Fact(rcept_no, "00159023", "11011", end, concept, "duration", date(2025, 1, 1), end, value, "c")


def test_q4_subtracts_same_concept_only() -> None:
    from stores.duckdb.metrics import pick_q4_pair
    dep, da = "ifrs-full_DepreciationExpense", "ifrs-full_DepreciationAndAmortisationExpense"
    annual = [(_fact(dep, 100, "2"), "own")]
    ytd = [(_fact(da, 90, "1"), "own")]
    assert pick_q4_pair(annual, ytd, (dep, da)) is None          # 개념이 다르면 빼지 않는다
    ytd.append((_fact(dep, 70, "1"), "own"))
    a, y = pick_q4_pair(annual, ytd, (dep, da))
    assert (a.concept, y.concept, a.value - y.value) == (dep, dep, 30)


def test_borrowings_component_alone_is_not_total(cur) -> None:
    rows = query_grid(cur, "00159023", ["borrowings"], max_quarters=4)["rows"]
    q4 = next(r for r in rows if r["quarter"] == "2025Q4")
    assert q4["value"] is None and q4["concept"] is None


def test_kt_capex_extension_concept_is_consolidated_only(cur) -> None:
    # 화면 지표(metrics.capex)와 같게: KT 확장 개념은 연결에만. 별도는 표준 개념만 본다
    con = _cells(query_grid(cur, "00190321", ["capex"], max_quarters=40), "capex")
    sep = _cells(query_grid(cur, "00190321", ["capex"], basis="separate", max_quarters=40), "capex")
    assert con["2025Q4"]["value"] == 3596
    assert sep["2025Q4"]["value"] is None


def test_quarter_without_three_month_fact_is_ytd_difference(cur) -> None:
    # 현금흐름표처럼 누적 값만 있는 분기: 3분기 3개월 = 3분기 누적 − 상반기 누적
    ocf = _cells(query_grid(cur, "00159023", ["ocf"], cumulative=False), "ocf")
    q3 = ocf["2025Q3"]
    assert q3["value"] == 9_000 - 5_500 and q3["period_type"] == "quarter" and q3["cite"] is None
    assert [(i["role"], i["value"]) for i in q3["derived"]["inputs"]] == [("ytd_q3", 9_000), ("ytd_q2", 5_500)]
    assert ocf["2025Q4"]["value"] is None             # 연간 누적이 없으면 계산하지 않는다
