"""PDF 인코더가 지킬 입출력과 유형자산 증감표 보충. 명세: docs/ai/statement-loading.md 5.9"""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Callable, Optional

Encoder = Callable[[Path, dict], bytes]
_encoder: Optional[Encoder] = None
SUPPLEMENT_ACCOUNTS = ("ifrs-full_PropertyPlantAndEquipment",)
MOVEMENT_KEYS = ("kind", "scope", "period", "account", "account_concept", "member", "member_concept", "item",
                 "item_concept", "value", "unit", "status", "note", "method", "label", "label_source", "table_no",
                 "r", "c", "section")


def register(encode: Optional[Encoder]) -> None:
    global _encoder
    _encoder = encode


def available() -> bool:
    return _encoder is not None


def to_doc(pdf_path, meta: dict) -> Optional[dict]:
    if _encoder is None:
        return None
    from parsers import parse
    raw = _encoder(Path(pdf_path), meta)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"{meta['rcept_no']}.xml"
        path.write_bytes(raw)
        res = parse(path)
    problems = check(res)
    if problems:
        raise ValueError("PDF 인코더 출력이 약속과 다릅니다: " + "; ".join(problems))
    return res


def check(res: dict) -> list[str]:
    from .from_doc import _DECIMALS, find_statements, read_table
    if res.get("file_type") != "xml":
        return [f"XML이 아님(file_type={res.get('file_type')!r})"]
    sts = find_statements(res)
    if not sts:
        return ["재무제표를 하나도 찾지 못함(제목 문단 바로 뒤에 숫자 표가 와야 한다)"]
    problems = []
    for st in sts:
        name = f"{st['scope']} {st['kind']}"
        if st["table"]["unit"] not in _DECIMALS:
            problems.append(f"{name}: 단위를 읽지 못함")
        rows, warnings = read_table(st, "11011", "2000-12-31")
        problems += [f"{name}: {w}" for w in warnings]
        if not rows:
            problems.append(f"{name}: 값이 있는 줄이 없음")
    return problems


def movement_rows(res: dict, rcept_no: str, xbrl: Optional[list] = None, accounts=SUPPLEMENT_ACCOUNTS,
                  source: str = "pdf") -> list[dict]:
    from parsers.facts import extract
    rows = []
    for i, f in enumerate(f for f in extract(res, xbrl=xbrl) if f.get("account_concept") in accounts):
        rows.append({"rcept_no": rcept_no, "seq": i, "source": source, **{k: f.get(k) for k in MOVEMENT_KEYS}})
    return rows
