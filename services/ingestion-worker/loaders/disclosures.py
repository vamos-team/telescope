"""수시공시 목록과 양식 칸을 배치의 DuckDB 판에 넣는다. 명세: docs/ai/disclosure-loading.md"""
from __future__ import annotations

import hashlib
import json
import logging
import zipfile
from datetime import date, timedelta
from pathlib import Path

from collectors.dart_disclosure import SOURCE
from parsers import disclosure_form
from parsers import market
from parsers.numbers import clean

log = logging.getLogger(__name__)

SCHEMA = """
CREATE SCHEMA IF NOT EXISTS disc;
CREATE OR REPLACE TABLE disc.filing (
    rcept_no VARCHAR PRIMARY KEY, corp_code VARCHAR NOT NULL, pblntf_ty VARCHAR NOT NULL, report_nm VARCHAR NOT NULL,
    flr_nm VARCHAR, rm VARCHAR, published_date DATE NOT NULL, quarter_end DATE, raw_file VARCHAR, raw_sha256 VARCHAR,
    format VARCHAR, form_code VARCHAR, form_name VARCHAR, corrects_date DATE, n_fields INTEGER NOT NULL,
    parse_status VARCHAR NOT NULL
);
CREATE OR REPLACE TABLE disc.field (
    rcept_no VARCHAR NOT NULL, seq INTEGER NOT NULL, section VARCHAR, table_no INTEGER, r INTEGER NOT NULL, c INTEGER,
    code VARCHAR, labels VARCHAR[], heads VARCHAR[], text VARCHAR, value DOUBLE, date DATE,
    PRIMARY KEY (rcept_no, seq)
);
"""
NO_FILE, PARSED, UNREADABLE = "no_file", "parsed", "unreadable"


def year_end_months(raw_dir: Path) -> dict[str, int]:
    out: dict[str, int] = {}
    for meta, raw in sorted(market.companies(raw_dir), key=lambda x: x[0]["collected_at"]):
        try:
            row = market.company(raw)
            out[row["corp_code"]] = int(row["acc_mt"])
        except (ValueError, TypeError, KeyError):
            continue
    return {corp: month for corp, month in out.items() if 1 <= month <= 12}


def quarter_end(day: date, year_end_month: int) -> date:
    months = sorted(((year_end_month + 3 * k - 1) % 12) + 1 for k in range(4))
    month = next((m for m in months if m >= day.month), None)
    year = day.year if month else day.year + 1
    month = month or months[0]
    return date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)


def _original(raw_dir: Path, row: dict) -> bytes:
    with zipfile.ZipFile(raw_dir / row["file"]) as z:
        names = z.namelist()
        main = f"{row['rcept_no']}.xml"
        return z.read(main if main in names else next(n for n in names if n.lower().endswith(".xml")))


def _read(raw_dir: Path, row: dict) -> tuple[str, str | None, dict]:
    empty = {"format": None, "form_code": None, "form_name": None, "corrects_date": None, "fields": []}
    if not row.get("file"):
        return NO_FILE, None, empty
    try:
        raw = _original(raw_dir, row)
        return PARSED, hashlib.sha256(raw).hexdigest(), disclosure_form.read(raw)
    except Exception as e:
        log.warning("수시공시 원문을 읽지 못함: %s (%s)", row.get("rcept_no"), type(e).__name__)
        return UNREADABLE, None, empty


def load_into(con, raw_dir: Path, corp_codes: list[str] | None = None) -> dict:
    raw_dir = Path(raw_dir)
    folders = sorted(p for p in (raw_dir / SOURCE).glob("*") if p.is_dir() and (not corp_codes or p.name in corp_codes))
    filings, fields = [], []
    stats = {"filings": 0, "fields": 0, NO_FILE: 0, UNREADABLE: 0}
    year_ends = year_end_months(raw_dir)
    for folder in folders:
        for path in sorted(folder.glob("*.json")):
            row = json.loads(path.read_text(encoding="utf-8"))
            status, sha, form = _read(raw_dir, row)
            day = row["rcept_dt"]
            published = date(int(day[:4]), int(day[4:6]), int(day[6:8]))
            quarter = quarter_end(published, year_ends[folder.name]) if folder.name in year_ends else None
            filings.append([row["rcept_no"], folder.name, row["pblntf_ty"], clean(row.get("report_nm")), clean(row.get("flr_nm")) or None,
                            clean(row.get("rm")) or None, published, quarter, row.get("file"), sha,
                            form["format"], form["form_code"], form["form_name"], form["corrects_date"], len(form["fields"]), status])
            fields += [[row["rcept_no"], seq, f["section"], f["table_no"], f["r"], f["c"], f["code"], f["labels"], f["heads"], f["text"],
                        f["value"], f["date"]] for seq, f in enumerate(form["fields"])]
            stats["filings"] += 1
            stats["fields"] += len(form["fields"])
            if status != PARSED:
                stats[status] += 1
    con.execute(SCHEMA)
    if filings:
        con.executemany(f"INSERT INTO disc.filing VALUES ({', '.join('?' * 16)})", filings)
    if fields:
        con.executemany(f"INSERT INTO disc.field VALUES ({', '.join('?' * 12)})", fields)
    return stats


def load(db_path: str | Path, raw_dir: Path, corp_codes: list[str] | None = None) -> dict:
    import duckdb
    con = duckdb.connect(str(db_path))
    try:
        con.execute("BEGIN")
        stats = load_into(con, raw_dir, corp_codes)
        con.execute("COMMIT")
        return stats
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()
