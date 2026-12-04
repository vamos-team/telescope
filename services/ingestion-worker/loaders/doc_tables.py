"""원문 표(정기공시·IR)를 배치의 DuckDB 판에 넣는다. ChromaDB에는 표 자리에 표 ID 한 줄만 남는다. 명세: docs/ai/document-loading.md 5.3"""
from __future__ import annotations

import json
from pathlib import Path

from loaders.dart_documents import note_keys
from loaders.ir_documents import doc_tables
from parsers.tables import recompute_units

SCHEMA = """
CREATE SCHEMA IF NOT EXISTS doc;
CREATE OR REPLACE TABLE doc.doc_table (
  table_id VARCHAR PRIMARY KEY, document_key VARCHAR NOT NULL, doc_version VARCHAR, doc_type VARCHAR NOT NULL, corp_code VARCHAR NOT NULL,
  rcept_no VARCHAR, period VARCHAR, published_date DATE NOT NULL, valid_to DATE, block_id VARCHAR, table_no INTEGER,
  page INTEGER, section_path VARCHAR[], title VARCHAR, unit VARCHAR, origin VARCHAR NOT NULL, xbrl_table_id VARCHAR,
  parse_status VARCHAR, encoder VARCHAR, n_rows INTEGER, n_cols INTEGER, rows VARCHAR[][], row_labels VARCHAR[],
  note_no VARCHAR, note_basis VARCHAR);
CREATE OR REPLACE TABLE doc.doc_cell (
  table_id VARCHAR NOT NULL, r INTEGER NOT NULL, c INTEGER NOT NULL, row_label VARCHAR, row_path VARCHAR[],
  col_path VARCHAR[], text VARCHAR, value DOUBLE, value_base DOUBLE, unit VARCHAR, period VARCHAR, src_ref VARCHAR,
  PRIMARY KEY (table_id, r, c));
"""


def write(out, docs_dir, items: list[dict]) -> dict:
    import duckdb
    docs_dir = Path(docs_dir)
    tables, cells = [], []
    for item in items:
        if not item.get("docJson"):
            continue
        doc = json.loads((docs_dir / item["docJson"]).read_text(encoding="utf-8"))
        doc["source"].update(published_date=item["publishedDate"], valid_to=item["validTo"])
        for t in doc.get("tables") or []:
            recompute_units(t)
        notes = note_keys(doc) if doc["source"].get("doc_type") == "DART" else {}
        for t in doc_tables(doc, doc.get("table_pointers"), doc.get("table_links")):
            rows = [[str(c or "") for c in r] for r in t["rows"]]
            tables.append([t["table_id"], t["document_key"], item["docVersion"], t["doc_type"], t["corp_code"], t["rcept_no"], t["period"],
                           t["published_date"], t["valid_to"], t["block_id"], t["table_no"], t["page"],
                           t["section_path"], t["title"], t["unit"], t["origin"], t["xbrl_table_id"],
                           t["parse_status"], t["encoder"], len(rows), max((len(r) for r in rows), default=0), rows,
                           list(dict.fromkeys(c["row_label"] for c in t["cells"] if c.get("row_label")))
                           or [r[0] for r in rows if r and r[0]], *notes.get(t["block_id"], (None, None))])
            cells += [[t["table_id"], c["r"], c["c"], c.get("row_label"), c.get("row_path") or [], c.get("col_path") or [],
                       c.get("text"), c.get("value"), c.get("value_base"), c.get("unit"), c.get("period"), c.get("src_ref")]
                      for c in t["cells"]]
    con = duckdb.connect(str(out))
    try:
        con.execute("BEGIN")
        con.execute(SCHEMA)
        if tables:
            con.executemany(f"INSERT INTO doc.doc_table VALUES ({', '.join('?' * 25)})", tables)
        if cells:
            con.executemany(f"INSERT INTO doc.doc_cell VALUES ({', '.join('?' * 12)})", cells)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()
    return {"tables": len(tables), "cells": len(cells),
            "vlm_tables": sum(t[15] == "vlm" for t in tables)}
