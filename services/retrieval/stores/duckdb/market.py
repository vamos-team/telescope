"""판의 시세(`market` 스키마, ingestion-worker loaders/market.py) 읽기. 종목 일별 종가와 KOSPI 종가만 읽는다.

종목은 `market.company.stock_code`로 찾고, KOSPI는 `symbol='KOSPI'` 행이다. 종가가 비었거나 0 이하인 행은 뺀다.
판에 `market`이 없으면 비어 있는 결과를 준다(다른 판으로 대신 찾지 않는다). 명세: docs/ai/news-market-loading.md 6장.
"""
from __future__ import annotations

from datetime import date
from typing import Any

KOSPI_SYMBOL = "KOSPI"
PRICE_UNIT = "원"
MAX_DAYS = 2000


def has_market(cur) -> bool:
    row = cur.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'market' "
                      "AND table_name IN ('company', 'price_daily')").fetchone()
    return bool(row and row[0] == 2)


def _closes(cur, symbol: str, as_of: date, days: int) -> list[dict[str, Any]]:
    rows = cur.execute("""
        SELECT trade_date, close FROM market.price_daily
        WHERE symbol = ? AND trade_date <= ? AND close IS NOT NULL AND close > 0
        ORDER BY trade_date DESC LIMIT ?
    """, [symbol, as_of, days]).fetchall()
    return [{"date": d.isoformat(), "close": float(c)} for d, c in reversed(rows)]


def price_history(cur, corp_code: str, as_of: date, days: int) -> dict[str, Any]:
    """기준 시점 이하 최근 `days`거래일의 종목·KOSPI 종가(오래된 순)와 마지막 종가.
    마지막 종가가 없으면 current_price는 None이다."""
    empty: dict[str, Any] = {"current_price": None, "stock": [], "kospi": [], "induty_code": None}
    if not has_market(cur):
        return empty
    days = max(1, min(int(days), MAX_DAYS))
    row = cur.execute("SELECT stock_code, induty_code FROM market.company WHERE corp_code = ?", [corp_code]).fetchone()
    stock = _closes(cur, row[0], as_of, days) if row and row[0] else []
    last = stock[-1] if stock else None
    return {
        "current_price": {"value": last["close"], "unit": PRICE_UNIT, "date": last["date"]} if last else None,
        "stock": stock,
        "kospi": _closes(cur, KOSPI_SYMBOL, as_of, days),
        "induty_code": (row[1] or None) if row else None,
    }
