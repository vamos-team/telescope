"""정기보고서 원문 XML에서 회사가 건 공시 링크를 읽는다. 명세: docs/ai/disclosure-loading.md"""
from __future__ import annotations

import re

from .disclosure_form import decode
from .numbers import clean

_RCEPT_NO = re.compile(r"\d{14}")


def read(raw: bytes) -> list[dict]:
    from lxml import html as lhtml

    text = re.sub(r"^<\?xml[^>]*\?>", "", decode(raw).lstrip())
    if not text.strip():
        return []
    code, title, out = None, None, []
    for el in lhtml.fromstring(text.replace("&cr;", "\n")).iter("title", "a"):
        if el.tag == "title":
            if el.get("aassocnote"):
                code, title = el.get("aassocnote"), clean(el.text_content())
        elif _RCEPT_NO.fullmatch(el.get("refno") or ""):
            out.append({"rcept_no": el.get("refno"), "text": clean(el.text_content()),
                        "section_code": code, "section_title": title})
    return out
