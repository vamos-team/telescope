"""수시공시 원문(DART XML, 거래소 HTML)에서 양식 칸을 읽는다. 명세: docs/ai/disclosure-loading.md"""
from __future__ import annotations

import re
from datetime import date

from .numbers import clean, parse_number

DART_XML, KRX_HTML, UNKNOWN = "dart_xml", "krx_html", "unknown"
_CELLS = {"td", "th", "te", "tu"}
_HIDDEN = re.compile(r"display\s*:\s*none", re.I)
_DIGITS = re.compile(r"\D")
_ANY_DATE = re.compile(r"(?<!\d)(\d{4}) ?[년.\-] ?(\d{1,2}) ?[월.\-] ?(\d{1,2})(?!\d)")


def read(raw: bytes) -> dict:
    from lxml import html as lhtml

    text = re.sub(r"^<\?xml[^>]*\?>", "", decode(raw).lstrip())
    out = {"format": UNKNOWN, "form_code": None, "form_name": None, "corrects_date": None, "fields": []}
    if not text.strip():
        return out
    root = lhtml.fromstring(re.sub(r"<br\s*/?>|&cr;", "\n", text, flags=re.I))
    name = root.find(".//document-name")
    if name is not None:
        out.update(format=DART_XML, form_code=name.get("acode") or None, form_name=clean(name.text_content()) or None)
    elif root.xpath("//*[contains(concat(' ', normalize-space(@class), ' '), ' xforms ')]"):
        title = root.xpath("//*[contains(concat(' ', normalize-space(@class), ' '), ' xforms_title ')]")
        out.update(format=KRX_HTML, form_name=(_visible(title[0]) or None) if title else None)
    else:
        return out
    block = root.find(".//correction") if out["format"] == DART_XML else next(iter(root.xpath("//*[@id='LIB_LC000']")), None)
    if block is not None:
        dates = [d for d in (_ymd(*m.groups()) for m in _ANY_DATE.finditer(_visible(block))) if d]
        out["corrects_date"] = dates[1] if len(dates) > 1 else None
    section, table_no, titled = None, 0, 0
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        if el.tag == "title" and el.get("aassocnote"):
            section = el.get("aassocnote")
        elif el.tag == "table":
            out["fields"] += [{**f, "section": section} for f in _fields(el, table_no)]
            table_no += 1
        elif el.tag.startswith("section-"):
            found = _titled(el)
            if found:
                label, body = found
                value, _ = parse_number(body)
                out["fields"].append({"table_no": None, "r": titled, "c": None, "code": None,
                                      "labels": [label], "heads": [], "text": body,
                                      "value": value if re.search(r"\d", body) else None, "date": _korean(body),
                                      "section": section})
                titled += 1
    return out


def _titled(el) -> tuple[str, str] | None:
    children = [c for c in el if isinstance(c.tag, str)]
    if not children or children[0].tag != "title" or children[0].get("aassocnote"):
        return None
    if any(c.tag != "p" for c in children[1:]):
        return None
    label, body = _visible(children[0]), clean(" ".join(_visible(c) for c in children[1:]))
    return (label, body) if label and body else None


def _korean(text: str) -> date | None:
    m = re.fullmatch(r"(\d{4})년 ?(\d{1,2})월 ?(\d{1,2})일", text)
    if not m:
        return None
    try:
        return date(*map(int, m.groups()))
    except ValueError:
        return None


def decode(raw: bytes) -> str:
    for enc in ("utf-8", "cp949"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def _visible(el) -> str:
    parts = [el.text or ""]
    for child in el:
        if isinstance(child.tag, str) and not _HIDDEN.search(child.get("style") or ""):
            parts.append(_visible(child))
        parts.append(child.tail or "")
    return clean(" ".join(parts))


def _span(el, name: str) -> int:
    return int(_DIGITS.sub("", el.get(name) or "") or 1)


def _cell(el) -> dict:
    tag = el.tag.lower()
    inputs = el.xpath(".//*[contains(concat(' ', normalize-space(@class), ' '), ' xforms_input ')]")
    if tag == "te":
        return {"is_value": True, "code": el.get("acode") or None, "text": _visible(el), "date": None}
    if tag == "tu":
        return {"is_value": True, "code": el.get("aunit") or None, "text": _visible(el), "date": _date(el.get("aunitvalue"))}
    if inputs:
        text = clean(" ".join(_visible(i) for i in inputs))
        return {"is_value": True, "code": None, "text": text, "date": _iso(text)}
    return {"is_value": False, "code": None, "text": _visible(el), "date": None}


def _date(value: str | None) -> date | None:
    if not value or not re.fullmatch(r"\d{8}", value):
        return None
    try:
        return date(int(value[:4]), int(value[4:6]), int(value[6:]))
    except ValueError:
        return None


def _ymd(y: str, m: str, d: str) -> date | None:
    try:
        return date(int(y), int(m), int(d))
    except ValueError:
        return None


def _iso(text: str) -> date | None:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _grid(table) -> list[dict[int, dict]]:
    rows: list[dict[int, dict]] = []
    carry: dict[int, tuple[int, dict]] = {}
    for tr in table.iter("tr"):
        if next(iter(tr.iterancestors("table")), None) is not table:
            continue
        row: dict[int, dict] = {}
        for c, (left, cell) in list(carry.items()):
            row[c] = cell
            carry[c] = (left - 1, cell)
            if left <= 1:
                del carry[c]
        c = 0
        for el in tr:
            if not isinstance(el.tag, str) or el.tag.lower() not in _CELLS:
                continue
            while c in row:
                c += 1
            cell = {**_cell(el), "origin": (len(rows), c)}
            for k in range(_span(el, "colspan")):
                row[c + k] = cell
                if _span(el, "rowspan") > 1:
                    carry[c + k] = (_span(el, "rowspan") - 1, cell)
            c += _span(el, "colspan")
        if row:
            rows.append(row)
    return rows


def _fields(table, table_no: int) -> list[dict]:
    rows = _grid(table)
    header = [not any(cell["is_value"] for cell in row.values()) for row in rows]
    out = []
    for r, row in enumerate(rows):
        for c in sorted(row):
            cell = row[c]
            if not cell["is_value"] or cell["origin"] != (r, c):
                continue
            value, _ = parse_number(cell["text"])
            out.append({"table_no": table_no, "r": r, "c": c, "code": cell["code"],
                        "labels": _distinct(row[k]["text"] for k in sorted(row) if k < c and not row[k]["is_value"]),
                        "heads": _heads(rows, header, r, c), "text": cell["text"],
                        "value": value if re.search(r"\d", cell["text"]) else None, "date": cell["date"]})
    return out


def _heads(rows: list[dict[int, dict]], header: list[bool], r: int, c: int) -> list[str]:
    k = r - 1
    while k >= 0 and not header[k]:
        k -= 1
    found = []
    while k >= 0 and header[k]:
        if c in rows[k]:
            found.append(rows[k][c]["text"])
        k -= 1
    return _distinct(reversed(found))


def _distinct(texts) -> list[str]:
    out: list[str] = []
    for t in texts:
        if t and t not in out:
            out.append(t)
    return out
