"""판의 시세 읽기(get_price_history의 저장소 부분)."""
from datetime import date

import duckdb

from stores.duckdb.market import price_history

SKT = "00159023"


def test_price_history_cuts_at_as_of_and_drops_bad_closes(cur):
    out = price_history(cur, SKT, date(2025, 9, 30), 121)
    assert out["stock"] == [{"date": "2025-09-25", "close": 50000.0}, {"date": "2025-09-30", "close": 51000.0}]
    assert out["kospi"] == [{"date": "2025-09-29", "close": 3400.5}, {"date": "2025-09-30", "close": 3450.25}]
    assert out["current_price"] == {"value": 51000.0, "unit": "원", "date": "2025-09-30"}


def test_price_history_keeps_last_n_trading_days_oldest_first(cur):
    out = price_history(cur, SKT, date(2025, 12, 31), 2)
    assert [p["date"] for p in out["stock"]] == ["2025-09-30", "2025-10-01"]
    assert out["current_price"]["value"] == 52000.0


def test_price_history_no_stock_rows_before_as_of(cur):
    out = price_history(cur, SKT, date(2025, 9, 1), 121)
    assert out == {"current_price": None, "stock": [], "kospi": [], "induty_code": "61220"}


def test_price_history_company_without_stock_code_keeps_kospi(cur):
    out = price_history(cur, "00190321", date(2025, 9, 30), 121)
    assert out["current_price"] is None and out["stock"] == [] and len(out["kospi"]) == 2


def test_price_history_carries_the_company_industry_code(cur):
    assert price_history(cur, SKT, date(2025, 9, 30), 121)["induty_code"] == "61220"
    assert price_history(cur, "00190321", date(2025, 9, 30), 121)["induty_code"] is None
    assert price_history(cur, "99999999", date(2025, 9, 30), 121)["induty_code"] is None


def test_price_history_without_market_schema_is_empty(tmp_path):
    con = duckdb.connect(str(tmp_path / "empty.duckdb"))
    assert price_history(con.cursor(), SKT, date(2025, 9, 30), 121) == {"current_price": None, "stock": [], "kospi": [],
                                                                          "induty_code": None}
    con.close()
