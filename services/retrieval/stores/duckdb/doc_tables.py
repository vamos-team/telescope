"""공용 문서(공시 원문·IR 자료)의 원문 표. 적재(#306)가 판 DuckDB의 doc 스키마에 넣는다.

    doc.doc_table  표 하나(table_id, doc_version, 발행일, 행·열 글자 그대로)
    doc.doc_cell   칸 하나(행·열 경로, 글자, 숫자 값, 단위)

table_id는 '{문서 키}#t{번호}'(코드가 읽은 표) 또는 '{문서 키}#v{블록}-{번호}'(VLM이 읽은 표)다.
허용된 문서 내용 버전(doc_version)의 표만 연다. 다른 버전으로 대신 열지 않는다.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from errors import DocumentNotAllowed, TableNotFound

_TABLE_ID = re.compile(r"[A-Za-z0-9._:-]{1,200}#(t\d{1,6}|v[A-Za-z0-9._-]{1,64}-\d{1,6})")

_TABLE_COLS = ("table_id", "doc_version", "document_key", "doc_type", "corp_code", "rcept_no", "period",
               "published_date", "page", "section_path", "title", "unit", "origin", "n_rows", "n_cols",
               "rows", "row_labels")
_CELL_COLS = ("r", "c", "row_label", "row_path", "col_path", "text", "value", "value_base", "unit", "period")


def is_table_id(table_id: str) -> bool:
    return bool(_TABLE_ID.fullmatch(table_id))


def get_screen_table(cur, table_id: str) -> dict[str, Any]:
    """화면용 원문 표. 글자 그대로의 행·열만 준다. 숫자를 검산하지 않아 값(value)은 주지 않는다(#436).
    판에 들어 있는 공용 문서의 표라 허용 목록을 보지 않는다."""
    row = None
    if is_table_id(table_id) and _has_doc_schema(cur):
        row = cur.execute("SELECT title, unit, origin, rows FROM doc.doc_table WHERE table_id = ?", [table_id]).fetchone()
    if row is None:
        raise TableNotFound("원문 표를 찾을 수 없습니다.", tableId=table_id)
    title, unit, origin, rows = row
    return {"tableId": table_id, "title": title or "", "unit": unit, "origin": origin, "rows": [list(r) for r in rows or []]}


def get_document_table(cur, table_id: str, keys: dict[str, str], as_of: date,
                       max_rows: int | None = None) -> dict[str, Any]:
    """keys는 허용 문서 번호 → doc_version. 표가 없거나 기준 시점 뒤면 TableNotFound,
    허용되지 않은 버전의 표면 DocumentNotAllowed."""
    if not is_table_id(table_id) or not _has_doc_schema(cur):
        raise TableNotFound("원문 표를 찾을 수 없습니다.", table_id=table_id)
    by_version = {v: k for k, v in keys.items()}
    rows = cur.execute(f"""
        SELECT {", ".join(_TABLE_COLS)} FROM doc.doc_table WHERE table_id = ?""", [table_id]).fetchall()
    if not rows:
        raise TableNotFound("원문 표를 찾을 수 없습니다.", table_id=table_id)
    allowed = [dict(zip(_TABLE_COLS, r)) for r in rows if r[1] in by_version]
    if not allowed:
        raise DocumentNotAllowed("허용된 문서 내용 버전의 표가 아닙니다.", table_id=table_id,
                                 doc_version=rows[0][1])
    t = allowed[0]
    if t["published_date"] > as_of:
        raise TableNotFound("기준 시점 뒤에 발행된 문서의 표입니다.", table_id=table_id)

    grid = t.pop("rows") or []
    shown = grid[:max_rows] if max_rows else grid
    cells = cur.execute(f"""
        SELECT {", ".join(_CELL_COLS)} FROM doc.doc_cell
        WHERE table_id = ? AND r < ? ORDER BY r, c""", [table_id, len(shown)]).fetchall()
    doc_id = by_version[t["doc_version"]]
    return {
        **t,
        "document_version_id": doc_id,
        "published_date": t["published_date"].isoformat(),
        "section_path": list(t["section_path"] or []),
        "row_labels": list(t["row_labels"] or [])[:len(shown)],
        "rows": [list(r) for r in shown],
        "cells": [dict(zip(_CELL_COLS, c)) for c in cells],
        "total_rows": len(grid),
        "truncated": len(shown) < len(grid),
        "cite": f"[doc:{doc_id}]",
    }


def _has_doc_schema(cur) -> bool:
    return cur.execute("""
        SELECT count(*) FROM information_schema.tables
        WHERE table_schema = 'doc' AND table_name IN ('doc_table', 'doc_cell')""").fetchone()[0] == 2
