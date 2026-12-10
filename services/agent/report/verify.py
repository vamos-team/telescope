"""보고서 확인 규칙(docs/ai/agent-report.md 7장). 블록 자리 확인(1~5)은 `fill.py`가 하고, 여기서는 나머지를 본다.

- 장 6개, 블록 24개, 차트 2개 상한.
- 제목은 보고서 결론을 요약한 45자 이내 글이다. 메모(묶음 이름)를 그대로 옮기지 않는다.
- 제목·결론 요약·`text`·`note`·`notes`의 숫자는 근거 블록의 값과 표기, 묶음 표 셀 값에 있는 것만 허용한다.
  요약 에이전트의 숫자 검사(`summary.verify._passes`)를 다시 쓴다.
- `[[블록 id]]`는 있는 블록을 가리킨다.
- 기준 시점 뒤 자료(표 접수일, 문서 발행일)가 없다.
틀린 곳 글은 "{블록 id}: {이유}"다. 블록이 아닌 칸은 title·lead·notes를 쓴다.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from report.fill import value_text
from report.loop import Draft
from report.scope import Scope
from summary.verify import _cite_label, _nums, _passes, _split_sentences

MAX_SECTIONS = 6
MAX_BLOCKS = 24
MAX_CHARTS = 2
MAX_TITLE = 45
TITLE_TOO_LONG = f"title: 제목은 {MAX_TITLE}자 이내로 보고서 결론을 요약합니다"
TITLE_IS_MEMO = "title: 메모를 옮기지 말고 보고서 결론을 요약한 제목을 씁니다"
REF_RE = re.compile(r"\[\[([^\[\]]+)\]\]")
# 틀린 숫자를 알리는 데만 쓴다. 판정은 _passes가 한다
_TOKEN_RE = re.compile(r"[+-]?\d[\d,]*(?:\.\d+)?\s*조(?:\s*\d[\d,]*(?:\.\d+)?\s*억원?)?원?"
                       r"|[+-]?\d[\d,]*(?:\.\d+)?\s*(?:억원|억|%p|%|조원|원|명|배|개)?")


def _block_texts(b: dict[str, Any]) -> list[str]:
    """근거 블록이 허용하는 숫자 글."""
    f = b.get("filled") or {}
    kind = b.get("type")
    out: list[str] = []
    if kind == "table":
        unit = f.get("unit") or ""
        header = f.get("header") or []
        for row in f.get("rows") or []:
            for i, v in enumerate(row.get("values") or []):
                if v is None:
                    continue
                period = header[i] if i < len(header) else ""
                out += [f"{period} {row.get('label')} {v}{unit}", f"{period} {row.get('label')} {value_text(v, unit)}"]
    elif kind == "calc":
        if f.get("display"):
            out.append(str(f["display"]))
        for i in f.get("inputs") or []:
            out.append(f"{i.get('period') or ''} {i.get('label')} {i.get('display')}")
    elif kind == "chart":
        spec = f.get("spec") or {}
        unit = spec.get("unit") or (f.get("args") or {}).get("unit") or ""
        labels = spec.get("labels") or []
        for s in spec.get("series") or []:
            for i, pt in enumerate(s.get("points") or []):
                if pt.get("value") is not None:
                    period = labels[i] if i < len(labels) else ""
                    out.append(f"{period} {s.get('name') or ''} {pt['value']}{unit}")
    return out


def _bad_numbers(text: str, allowed: set) -> list[str]:
    """허용되지 않은 숫자 표기. 문장 단위로 판정하고, 걸린 문장에서 따로 봐도 허용되지 않는 숫자를 알린다."""
    bad: list[str] = []
    for sentence in _split_sentences(REF_RE.sub(" ", text)):
        if _passes(sentence, allowed):
            continue
        tokens = [m.group(0).strip() for m in _TOKEN_RE.finditer(sentence)
                  if m.group(0).strip() and not _passes(m.group(0), allowed)]
        bad += tokens or [sentence]
    return bad


def verify(draft: Draft, sections: list[dict[str, Any]], scope: Scope, as_of: date) -> list[str]:
    """틀린 곳 목록. 비었으면 통과다."""
    problems: list[str] = []
    blocks = [b for s in sections for b in s.get("blocks") or []]
    if len(sections) > MAX_SECTIONS:
        problems.append(f"장은 {MAX_SECTIONS}개까지입니다")
    if len(blocks) > MAX_BLOCKS:
        problems.append(f"블록은 {MAX_BLOCKS}개까지입니다")
    if sum(b.get("type") == "chart" for b in blocks) > MAX_CHARTS:
        problems.append(f"차트는 {MAX_CHARTS}개까지입니다")

    texts = [_cite_label(line) for line in scope.lines.values()]
    for b in blocks:
        texts += _block_texts(b)
    allowed = _nums(texts)
    ids = {str(b.get("id")) for b in blocks if b.get("id")}

    def check_text(where: str, text: str) -> None:
        for bad in _bad_numbers(text, allowed):
            problems.append(f"{where}: 블록에 없는 숫자 {bad}")
        for ref in REF_RE.findall(text):
            if ref.strip() not in ids:
                problems.append(f"{where}: 없는 블록을 가리킵니다: [[{ref}]]")

    title = draft.title.strip()
    if len(title) > MAX_TITLE:
        problems.append(TITLE_TOO_LONG)
    if title and title == scope.bundle.name.strip():
        problems.append(TITLE_IS_MEMO)
    check_text("title", draft.title)
    check_text("lead", draft.lead)
    for note in draft.notes:
        check_text("notes", note)
    for b in blocks:
        bid = str(b.get("id"))
        if b.get("type") in ("text", "note"):
            check_text(bid, str(b.get("text") or ""))
        f = b.get("filled") or {}
        published = f.get("rceptDate") if b.get("type") == "table" else f.get("publishedDate")
        if published and str(published)[:10] > as_of.isoformat():
            problems.append(f"{bid}: 기준 시점 뒤 자료입니다")
    return problems
