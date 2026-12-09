"""⑤ 확인. docs/ai/agent-analyst-view.md 6장."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

from prediction.pipeline import numbers
from summary.verify import (
    CITE_RE,
    MD_EMPHASIS_RE,
    MD_HEADER_RE,
    MD_HR_RE,
    MD_LIST_PREFIX_RE,
    MD_TABLE_SEP_RE,
    _for_check,
    _nums,
    _passes,
    _split_sentences,
    _tidy,
)

from analyst.write import DIRECTION_WORDS, OPINION_WORDS

log = logging.getLogger(__name__)

TITLE_MAX = 28
MODEL_TERM_RE = re.compile(r"확률|가중치|신뢰도|레버|예측\s*모델|모델\s*(?:출력|결과|이|은|의|에)|Jupeter|퍼센트\s*확신")
TABLE_CITE_RE = re.compile(r"^\[(\d+:[^#\]]+)#r(\d+)c(\d+)\]$")
TERM_RE = re.compile(r"(?<![A-Za-z0-9.])(?![1-4]Q\d{2}(?![A-Za-z0-9])|\d{4}Q[1-4](?![A-Za-z0-9]))"
                     r"(?=[A-Za-z0-9]*[A-Za-z])(?=[A-Za-z0-9]*\d)[A-Za-z0-9]+(?![A-Za-z0-9.])")


def _has_numbers(text: str) -> bool:
    return bool(numbers(_for_check(TERM_RE.sub(" ", text))))


@dataclass
class Checked:
    body: str
    cited: list[str]
    notes: list[str] = field(default_factory=list)
    dropped_cites: int = 0


def _sentence(sentence: str, evidence: dict[str, dict[str, Any]],
              allowed: dict[str, set]) -> tuple[str | None, list[str], int, str | None]:
    raw = CITE_RE.findall(sentence)
    valid = [c for c in dict.fromkeys(raw) if c in evidence]
    dropped = len([c for c in raw if c not in evidence])
    cleaned = _tidy(CITE_RE.sub(lambda m: m.group(0) if m.group(0) in evidence else "", sentence))
    text = _tidy(CITE_RE.sub(" ", cleaned))
    if not text:
        return None, [], dropped, None
    has_numbers = _has_numbers(text)
    if MODEL_TERM_RE.search(text):
        reason = "모델 용어"
    elif has_numbers and not valid:
        reason = "숫자에 근거 cite 없음"
    elif has_numbers and not _passes(cleaned, set().union(*(allowed[c] for c in valid))):
        reason = "숫자가 인용한 근거와 다름"
    else:
        return cleaned, valid, dropped, None
    log.info("애널리스트 요약 문장을 뺐습니다(%s): %s", reason, text[:160])
    return None, [], dropped, f"{text} → {reason}"


def check_body(body: str, evidence: dict[str, dict[str, Any]]) -> Checked:
    allowed = {c: _nums([line.get("text") or ""]) for c, line in evidence.items()}
    paragraphs: list[list[str]] = [[]]
    out = Checked(body="", cited=[])
    for raw_line in body.splitlines():
        if not raw_line.strip():
            paragraphs.append([])
            continue
        if MD_HR_RE.match(raw_line) or MD_TABLE_SEP_RE.match(raw_line) or MD_HEADER_RE.match(raw_line):
            continue
        line = MD_EMPHASIS_RE.sub("", raw_line)
        lst = MD_LIST_PREFIX_RE.match(line)
        if lst:
            line = line[lst.end():]
        for sentence in _split_sentences(line):
            kept, cites, dropped, note = _sentence(sentence, evidence, allowed)
            out.dropped_cites += dropped
            if kept:
                paragraphs[-1].append(kept)
                out.cited += [c for c in cites if c not in out.cited]
            elif note:
                out.notes.append(note)
    out.body = "\n\n".join(" ".join(p) for p in paragraphs if p)
    return out


def fallback_body(sig: dict[str, Any]) -> str:
    opinion = OPINION_WORDS[sig["opinion"]["label"]]
    direction = DIRECTION_WORDS[sig["targetDirection"]["label"]]
    keywords = [a["keyword"] for a in sig["agenda"] if not _has_numbers(a["keyword"])][:3]
    text = f"투자의견은 {opinion}, 목표가 방향은 {direction}입니다."
    return f"{text} 주요 쟁점은 {', '.join(keywords)}입니다." if keywords else text


def title_ok(title: str) -> bool:
    t = title.strip()
    return (0 < len(t) <= TITLE_MAX and not CITE_RE.search(t) and not re.search(r"\d", TERM_RE.sub(" ", t))
            and not MODEL_TERM_RE.search(t))


def fallback_title(company: str, sig: dict[str, Any]) -> str:
    base = f"{company} {OPINION_WORDS[sig['opinion']['label']]} 의견"
    for a in sig["agenda"]:
        title = f"{base}, {a['keyword']} 주목"
        if title_ok(title):
            return title
    return base


def evidence_tables(cites: list[str]) -> list[dict[str, Any]]:
    tables: dict[str, tuple[set[int], set[int]]] = {}
    for c in cites:
        m = TABLE_CITE_RE.match(c)
        if m:
            rows, cols = tables.setdefault(m.group(1), (set(), set()))
            rows.add(int(m.group(2)))
            cols.add(int(m.group(3)))
    return [{"tableId": t, "rows": sorted(r), "cols": sorted(c)} for t, (r, c) in tables.items()]
