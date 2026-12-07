"""점과 점을 잇는 선을 배치의 DuckDB 판에 넣는다. 명세: docs/ai/disclosure-loading.md"""
from __future__ import annotations

import json
import logging
import zipfile
from pathlib import Path

from collectors import dart_document
from parsers import report_links

log = logging.getLogger(__name__)

SCHEMA = """
CREATE SCHEMA IF NOT EXISTS rel;
CREATE TABLE IF NOT EXISTS rel.link (
    kind VARCHAR NOT NULL, src VARCHAR NOT NULL, seq INTEGER NOT NULL, dst VARCHAR NOT NULL, corp_code VARCHAR,
    src_part VARCHAR, src_label VARCHAR, note VARCHAR, known_date DATE NOT NULL,
    PRIMARY KEY (kind, src, seq)
);
"""
REPORT_CITES_FILING = "report_cites_filing"


def filing_key(rcept_no: str) -> str:
    return f"dart:{rcept_no}"


def replace(con, kind: str, rows: list[list]) -> None:
    con.execute(SCHEMA)
    con.execute("DELETE FROM rel.link WHERE kind = ?", [kind])
    if rows:
        con.executemany(f"INSERT INTO rel.link VALUES ({', '.join('?' * 9)})", rows)


def report_citations(con, raw_dir: Path, corp_codes: list[str] | None = None) -> dict:
    raw_dir = Path(raw_dir)
    rows, stats = [], {"reports": 0, "links": 0, "unreadable": 0}
    for folder in sorted(p for p in (raw_dir / dart_document.SOURCE).glob("*") if p.is_dir()):
        if corp_codes and folder.name not in corp_codes:
            continue
        for meta_path in sorted(folder.glob("*.json")):
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            rcept_no = meta["rcept_no"]
            try:
                with zipfile.ZipFile(meta_path.with_suffix(".zip")) as z:
                    found = report_links.read(z.read(f"{rcept_no}.xml"))
            except Exception as e:
                log.warning("정기보고서 원문의 공시 링크를 읽지 못함: %s (%s)", rcept_no, type(e).__name__)
                stats["unreadable"] += 1
                continue
            stats["reports"] += 1
            stats["links"] += len(found)
            rows += [[REPORT_CITES_FILING, filing_key(rcept_no), seq, filing_key(f["rcept_no"]), folder.name,
                      f["section_code"], f["section_title"], f["text"] or None, dart_document.rcept_date(rcept_no)]
                     for seq, f in enumerate(found)]
    replace(con, REPORT_CITES_FILING, rows)
    return stats


def load(db_path: str | Path, raw_dir: Path, corp_codes: list[str] | None = None) -> dict:
    import duckdb
    con = duckdb.connect(str(db_path))
    try:
        con.execute("BEGIN")
        stats = {REPORT_CITES_FILING: report_citations(con, raw_dir, corp_codes)}
        con.execute("COMMIT")
        return stats
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()
