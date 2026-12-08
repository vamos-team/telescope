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

from errors import DocumentNotAllowed, InvalidQuery, TableNotFound
from stores.duckdb import xbrl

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


def find_note_doc_tables(cur, rcept_no: str, note_no: str, basis: str,
                         as_of: date | None = None) -> list[dict[str, Any]]:
    """XBRL 주석이 없는 공시에서 주석 번호(note_no)와 연결/별도(basis: consolidated · separate)가 맞는 원문 주석 표들.
    적재가 정기공시 주석 절의 표에 note_no('12', '19-1', 제목 하나가 두 주석이면 '17, 18')와 note_basis를 붙인다.
    번호는 SQL 등호가 아니라 xbrl.note_matches로 비교한다('17, 18'은 17로도 18로도 찾는다).
    기준 시점이 있으면 published_date <= 기준일인 표만. 접수번호를 정한 조회라 valid_to(다음 정정본이 나온 날)는 보지 않는다
    (XBRL 주석 찾기 · get_document_table과 같다). 열이 없는 판이나 결과가 없으면 빈 목록이다."""
    if not _has_note_keys(cur):
        return []
    found = []
    for table_id, title, no, table_no, origin, published in cur.execute("""
            SELECT table_id, title, note_no, table_no, origin, published_date FROM doc.doc_table
            WHERE rcept_no = ? AND note_basis = ? AND note_no IS NOT NULL""", [rcept_no, basis]).fetchall():
        if as_of is not None and published > as_of:
            continue
        if xbrl.note_matches(no, note_no):
            found.append(((xbrl.note_numbers(no), table_no or 0, table_id), {
                "tableId": table_id, "title": title or "", "noteNo": no, "basis": xbrl.BASIS_KO[basis],
                "source": "doc", "origin": origin}))
    key = lambda k: ([[int(x) for x in n.split("-")] for n in k[0]], k[1], k[2])
    return [t for k, t in sorted(found, key=lambda f: key(f[0]))]


def _has_note_keys(cur) -> bool:
    return cur.execute("""
        SELECT count(*) FROM information_schema.columns
        WHERE table_schema = 'doc' AND table_name = 'doc_table' AND column_name IN ('note_no', 'note_basis')""").fetchone()[0] == 2


MAX_SEARCH_KEYWORDS = 5
MAX_SEARCH_LIMIT = 20
MAX_MATCHED_ROWS = 3  # 표마다 낱말이 있는 행을 앞에서부터 이만큼 준다
MAX_CELL_TEXT = 80


def search_document_tables(cur, corp_code: str, keywords: list[str], keys: dict[str, str], as_of: date,
                           limit: int = 5) -> list[dict[str, Any]]:
    """회사의 허용 문서 원문 표 중 낱말이 든 행(머리 행 빼고)이 있는 표. 대소문자를 가리지 않는 글자 일치다(임베딩 없음).
    드문 낱말(맞은 표가 적은 낱말)이 맞을수록 앞, 같으면 최근 발행 순이다. 표 안의 행도 같은 기준으로 앞에 둔다.
    matched는 맞은 낱말 수다. keys는 허용 문서 번호 → doc_version."""
    words = list(dict.fromkeys(k.strip().lower() for k in keywords if k.strip()))[:MAX_SEARCH_KEYWORDS]
    if not words:
        raise InvalidQuery("찾을 낱말이 없습니다.")
    if not keys or not _has_doc_schema(cur):
        return []
    by_version = {v: k for k, v in keys.items()}
    text = "lower(array_to_string(flatten(rows[2:]), ' '))"
    rows = cur.execute(f"""
        SELECT table_id, doc_version, doc_type, period, published_date, section_path, title, rows
        FROM doc.doc_table
        WHERE corp_code = ? AND published_date <= ? AND list_contains(?, doc_version)
          AND ({" OR ".join(f"instr({text}, ?) > 0" for _ in words)})""",
                       [corp_code, as_of, list(by_version), *words]).fetchall()
    tables = []
    for table_id, version, doc_type, period, published, section_path, title, grid in rows:
        body = [list(r) for r in (grid or [])[1:]]
        joined = " ".join(c or "" for r in body for c in r).lower()
        tables.append((table_id, version, doc_type, period, published, section_path, title, grid, body,
                       {w for w in words if w in joined}))
    # 드문 낱말일수록 무겁게 센다(맞은 표 수의 역수). 흔한 낱말(예: 투자)만 맞은 표가 드문 이름이 맞은 표를 밀어내지 않게 한다
    weight = {w: 1 / max(1, sum(w in t[-1] for t in tables)) for w in words}
    out = []
    for table_id, version, doc_type, period, published, section_path, title, grid, body, found in tables:
        def row_score(r: list[str | None]) -> float:
            text = " ".join(c or "" for c in r).lower()
            return sum(weight[w] for w in words if w in text)

        hits = sorted((r for r in body if row_score(r) > 0), key=row_score, reverse=True)
        doc_id = by_version[version]
        out.append({
            "table_id": table_id, "document_version_id": doc_id, "doc_type": doc_type, "period": period,
            "published_date": published.isoformat(), "section": (list(section_path or []) or [""])[-1],
            "title": title or "", "matched": len(found),
            "header": [(c or "")[:MAX_CELL_TEXT] for c in (grid or [[]])[0]],
            "rows": [[(c or "")[:MAX_CELL_TEXT] for c in r] for r in hits[:MAX_MATCHED_ROWS]],
            "cite": f"[doc:{doc_id}]",
            "_score": sum(weight[w] for w in found),
        })
    out.sort(key=lambda t: (t["_score"], t["published_date"]), reverse=True)
    return [{k: v for k, v in t.items() if k != "_score"} for t in out[:limit]]


def _has_doc_schema(cur) -> bool:
    return cur.execute("""
        SELECT count(*) FROM information_schema.tables
        WHERE table_schema = 'doc' AND table_name IN ('doc_table', 'doc_cell')""").fetchone()[0] == 2
