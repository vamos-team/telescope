"""시세·기업개황 원본을 DuckDB 판의 market 스키마에 넣는다. 원본 열 그대로, 모델 입력 모양으로 바꾸지 않는다. 명세: docs/ai/news-market-loading.md

판을 만들 때의 대상 회사 목록(`market.target_company`, #904)도 같은 단계에서 넣는다. 적재 요청의 회사 목록(#902)이 있으면
그 값을, 없으면(예전 backend) 수집 설정 `collectors/news_sources.json`의 회사를 쓴다. retrieval은 판마다 이 표로 회사를 읽는다."""
from __future__ import annotations

import json
from pathlib import Path

from parsers import market as parse
from parsers.news import parse_time, utc

SCHEMA = """
CREATE SCHEMA IF NOT EXISTS market;
CREATE TABLE IF NOT EXISTS market.company (
    corp_code VARCHAR PRIMARY KEY, corp_name VARCHAR, corp_name_eng VARCHAR, stock_name VARCHAR, stock_code VARCHAR,
    ceo_nm VARCHAR, corp_cls VARCHAR, jurir_no VARCHAR, bizr_no VARCHAR, adres VARCHAR, hm_url VARCHAR, ir_url VARCHAR,
    phn_no VARCHAR, fax_no VARCHAR, induty_code VARCHAR, est_dt VARCHAR, acc_mt VARCHAR,
    raw_json VARCHAR NOT NULL, source_file VARCHAR NOT NULL, collected_at TIMESTAMP NOT NULL
);
CREATE TABLE IF NOT EXISTS market.target_company (
    corp_code VARCHAR PRIMARY KEY, short_name VARCHAR NOT NULL, name VARCHAR NOT NULL, stock_code VARCHAR,
    news_queries VARCHAR[] NOT NULL, position INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS market.price_daily (
    symbol VARCHAR NOT NULL, trade_date DATE NOT NULL,
    open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE, volume DOUBLE, foreign_exhaustion_rate DOUBLE,
    extra_json VARCHAR, source_file VARCHAR NOT NULL, collected_at TIMESTAMP NOT NULL,
    PRIMARY KEY (symbol, trade_date)
);
"""


def parse_time_utc(raw: str):
    return utc(parse_time(raw))


NUMERIC = ("open", "high", "low", "close", "volume", "foreign_exhaustion_rate")
_BAD = (ValueError, SyntaxError, IndexError, TypeError, KeyError)


def _price_row(meta: dict, r: dict) -> tuple:
    extra = dict(r["extra"])
    nums = []
    for k in NUMERIC:
        v = r.get(k)
        if v is None or (isinstance(v, (int, float)) and not isinstance(v, bool)):
            nums.append(v)
        else:
            nums.append(None)
            extra[k] = v
    return (meta["symbol"], r["trade_date"], *nums, json.dumps(extra, ensure_ascii=False) if extra else None,
            meta["file"], parse_time_utc(meta["collected_at"]))


def targets(companies: list[dict] | None, corp_codes: list[str] | None = None) -> list[dict]:
    """판에 남길 대상 회사 목록(#904). 적재 요청의 회사 목록이 있으면 그 순서대로(같은 고유번호는 첫 항목만), 없으면
    수집 설정의 회사 중 `corp_codes`에 든 회사를 설정 순서대로 쓴다. 한 회사: `corp_code`·`short_name`·`name`·`stock_code`·`news_queries`."""
    if companies:
        out = []
        seen: set[str] = set()
        for c in companies:
            # 같은 고유번호가 두 번 오면 첫 항목만 남긴다. 표의 PK 위반으로 시세 단계 전체(시세·기업개황)를 잃지 않게 한다
            if c["corp_code"] in seen:
                continue
            seen.add(c["corp_code"])
            name = c.get("name") or c.get("short_name") or c["corp_code"]
            out.append({"corp_code": c["corp_code"], "short_name": c.get("short_name") or name, "name": name,
                        "stock_code": c.get("stock_code") or None,
                        "news_queries": [q for q in (c.get("news_queries") or []) if q]})
        return out
    from parsers.news import sources

    wanted = None if corp_codes is None else set(corp_codes)
    return [{"corp_code": code, "short_name": c.get("short") or c.get("name") or code, "name": c.get("name") or code,
             "stock_code": c.get("stock_code") or None, "news_queries": list(c.get("queries") or [])}
            for code, c in sources()["corps"].items() if wanted is None or code in wanted]


def load_into(con, raw_dir: Path, corp_codes: list[str] | None = None, target_companies: list[dict] | None = None) -> dict:
    con.execute(SCHEMA)
    con.execute("DELETE FROM market.company")
    con.execute("DELETE FROM market.price_daily")
    con.execute("DELETE FROM market.target_company")
    target_rows = targets(target_companies, corp_codes)
    if target_rows:
        con.executemany("INSERT INTO market.target_company VALUES (?, ?, ?, ?, ?, ?)",
                        [(r["corp_code"], r["short_name"], r["name"], r["stock_code"], r["news_queries"], i)
                         for i, r in enumerate(target_rows)])
    bad: list[str] = []
    company: dict[str, list] = {}
    for meta, raw in sorted(parse.companies(raw_dir), key=lambda x: x[0]["collected_at"]):
        try:
            row = parse.company(raw)
        except _BAD:
            bad.append(meta["file"])
            continue
        if row["corp_code"] and (corp_codes is None or row["corp_code"] in corp_codes):
            company[row["corp_code"]] = [*(row[k] for k in parse.COMPANY_FIELDS), row["raw_json"], meta["file"],
                                         parse_time_utc(meta["collected_at"])]
    if company:
        cols = [*parse.COMPANY_FIELDS, "raw_json", "source_file", "collected_at"]
        con.executemany(f"INSERT INTO market.company ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                        list(company.values()))
    latest: dict[tuple[str, object], tuple] = {}
    for meta, raw in sorted(parse.price_snapshots(raw_dir), key=lambda x: x[0]["collected_at"]):
        try:
            _, rows = parse.sise_rows(raw)
        except _BAD:
            bad.append(meta["file"])
            continue
        for r in rows:
            latest[(meta["symbol"], r["trade_date"])] = _price_row(meta, r)
    if latest:
        con.executemany("INSERT INTO market.price_daily VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", list(latest.values()))
    return {"companies": len(company), "symbols": len({k[0] for k in latest}), "price_rows": len(latest),
            "targets": len(target_rows), "bad_files": bad}


def load(db_path: str | Path, raw_dir: Path, corp_codes: list[str] | None = None,
         target_companies: list[dict] | None = None) -> dict:
    import duckdb
    con = duckdb.connect(str(db_path))
    try:
        con.execute("BEGIN")
        stats = load_into(con, Path(raw_dir), corp_codes, target_companies)
        con.execute("COMMIT")
        return stats
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()
