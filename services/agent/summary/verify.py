"""④ verify: 정리 글의 cite와 숫자를 근거 줄·사실과 대조한다(docs/ai/agent-summary.md 6장 ④).

- 근거 범위 밖 cite는 제거하고 droppedCites에 기록한다.
- 근거에 없는 숫자가 든 문장(또는 리스트 항목·표 행)만 제거하고 blankedSentences에 기록한다.
- 마크다운 구조 숫자(번호 목록, 헤더 번호, 분기 표기)는 오탐하지 않도록 전처리한다.
- '(메모)'가 포함된 문장에 한해 사용자 메모의 숫자를 허용한다.
"""

from __future__ import annotations

import re
from typing import Any

from analysis.common import evidence_label, quarter_label
from job_shell.jobs.pipeline import PipelineError
from prediction.pipeline import numbers, unsupported

from summary.write import SummaryDraft

SCHEMA_VERSION = 1
EMPTY_AFTER_VERIFY_MESSAGE = "근거로 확인되는 정리 글을 만들지 못했습니다."

CITE_RE = re.compile(r"\[[^\[\]\s]+\]")
UNIT_PARTICLE_RE = re.compile(r"(\d)\s*(조원|십억원|백만원|천원|억원|원|개|건|명)(?=[가-힣])")
MD_HEADER_PREFIX_RE = re.compile(r"^(\s*#{1,6}\s+)(?:\d+[.)]\s*)?")
MD_LIST_PREFIX_RE = re.compile(r"^(\s*(?:[-*+]|\d+[.)])\s+)")
MD_HR_RE = re.compile(r"^\s*(?:[-*_]\s*){3,}$")
MD_TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-+:?\s*\|)+\s*:?-+:?\s*\|?\s*$")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。])\s+")


def _for_check(text: str) -> str:
    """숫자 검사용 전처리: cite를 제거하고 금액·개수 단위 뒤 조사를 띄운다.
    기간 표기(4Q25, 2026년 1분기 등)는 prediction.pipeline.numbers()의 기간 매칭(#364)을 위해 보존한다.
    """
    cleaned = CITE_RE.sub(" ", text)
    return UNIT_PARTICLE_RE.sub(r"\1\2 ", cleaned)


def _strip_invalid_cites(text: str, valid_cites: set[str]) -> tuple[str, int]:
    dropped = 0

    def repl(match: re.Match[str]) -> str:
        nonlocal dropped
        token = match.group(0)
        if token in valid_cites:
            return token
        dropped += 1
        return ""

    out = CITE_RE.sub(repl, text)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r" +([.,!?;:])", r"\1", out)
    return out.strip(), dropped


def _period_prefix(period: str | None) -> str:
    if not period:
        return ""
    if len(period) == 6 and period[4] == "Q":
        return f"{quarter_label(period)} "
    if len(period) == 4 and period.isdigit():
        return f"{period}년 "
    return f"{period} "


def _allowed_numbers(
    lines: dict[str, dict[str, Any]],
    facts: list[dict[str, Any]],
    memos: list[dict[str, Any]],
) -> tuple[set, set]:
    fact_texts: list[str] = []
    for line in lines.values():
        fact_texts.append(f"{_period_prefix(line.get('period'))}{evidence_label(line)}")
        if line.get("text"):
            fact_texts.append(line["text"])
    for fact in facts:
        if fact.get("text"):
            fact_texts.append(fact["text"])

    fact_allowed = set().union(*(numbers(_for_check(t)) for t in fact_texts)) if fact_texts else set()
    memo_texts = [m["text"] for m in memos if m.get("text")]
    memo_nums = set().union(*(numbers(_for_check(t)) for t in memo_texts)) if memo_texts else set()
    return fact_allowed, fact_allowed | memo_nums


def _check_segment(segment: str, fact_allowed: set, memo_allowed: set) -> bool:
    """문장/항목 하나가 허용 숫자 규칙을 통과하면 True."""
    allowed = memo_allowed if "(메모)" in segment else fact_allowed
    return not unsupported(_for_check(segment), allowed)


def _filter_sentences(text: str, fact_allowed: set, memo_allowed: set) -> tuple[str, int]:
    kept: list[str] = []
    blanked = 0
    for sentence in SENTENCE_SPLIT_RE.split(text.strip()):
        s = sentence.strip()
        if not s:
            continue
        if _check_segment(s, fact_allowed, memo_allowed):
            kept.append(s)
        else:
            blanked += 1
    return " ".join(kept), blanked


def _verify_body(
    body: str,
    valid_cites: set[str],
    fact_allowed: set,
    memo_allowed: set,
) -> tuple[str, int, int]:
    dropped_cites = 0
    blanked_sentences = 0
    out_lines: list[str] = []

    for raw_line in body.splitlines():
        if not raw_line.strip():
            out_lines.append("")
            continue
        if MD_HR_RE.match(raw_line) or MD_TABLE_SEP_RE.match(raw_line):
            out_lines.append(raw_line)
            continue

        # 마크다운 표 행은 행 전체를 단위로 검사한다
        if raw_line.strip().startswith("|") and raw_line.strip().endswith("|"):
            cleaned_row, d = _strip_invalid_cites(raw_line, valid_cites)
            dropped_cites += d
            if _check_segment(cleaned_row, fact_allowed, memo_allowed):
                out_lines.append(cleaned_row)
            else:
                blanked_sentences += 1
            continue

        # 헤더(# / ## 1. 등): 접두사의 번호는 제외하고 제목 텍스트만 검사
        hdr_match = MD_HEADER_PREFIX_RE.match(raw_line)
        if hdr_match:
            prefix = raw_line[: hdr_match.end()]
            rest = raw_line[hdr_match.end() :]
            cleaned_rest, d = _strip_invalid_cites(rest, valid_cites)
            dropped_cites += d
            if cleaned_rest and _check_segment(cleaned_rest, fact_allowed, memo_allowed):
                out_lines.append(f"{prefix}{cleaned_rest}")
            else:
                blanked_sentences += 1
            continue

        # 리스트 항목(- / * / 1. 등): 접두사를 떼고 문장 단위로 검사
        list_match = MD_LIST_PREFIX_RE.match(raw_line)
        if list_match:
            prefix = list_match.group(1)
            rest = raw_line[list_match.end() :]
            cleaned_rest, d = _strip_invalid_cites(rest, valid_cites)
            dropped_cites += d
            kept_text, b = _filter_sentences(cleaned_rest, fact_allowed, memo_allowed)
            blanked_sentences += b
            if kept_text:
                out_lines.append(f"{prefix}{kept_text}")
            continue

        # 일반 문단: 문장 단위로 검사
        cleaned_line, d = _strip_invalid_cites(raw_line, valid_cites)
        dropped_cites += d
        kept_text, b = _filter_sentences(cleaned_line, fact_allowed, memo_allowed)
        blanked_sentences += b
        if kept_text:
            out_lines.append(kept_text)

    # 연속 빈 줄 정리
    normalized: list[str] = []
    for ln in out_lines:
        if not ln and (not normalized or not normalized[-1]):
            continue
        normalized.append(ln)
    while normalized and not normalized[-1]:
        normalized.pop()

    return "\n".join(normalized).strip(), dropped_cites, blanked_sentences


def verify(
    draft: SummaryDraft,
    *,
    lines: dict[str, dict[str, Any]],
    facts: list[dict[str, Any]],
    memos: list[dict[str, Any]],
    used_card_ids: list[str],
    expanded_source_card_ids: list[str],
    skipped: list[dict[str, str]],
    warnings: list[str],
    data_version_id: int | None,
) -> dict[str, Any]:
    """초안을 검증하고 계약 7.3 모양의 최종 결과 dict를 반환한다."""
    valid_cites = set(lines) | {f["cite"] for f in facts if f.get("cite")}
    fact_allowed, memo_allowed = _allowed_numbers(lines, facts, memos)

    body, dropped_cites, blanked_sentences = _verify_body(
        draft.body,
        valid_cites,
        fact_allowed,
        memo_allowed,
    )
    if not body:
        raise PipelineError(EMPTY_AFTER_VERIFY_MESSAGE)

    title, title_dropped = _strip_invalid_cites(draft.title, valid_cites)
    dropped_cites += title_dropped
    if not title or not _check_segment(title, fact_allowed, memo_allowed):
        title = "AI 정리"

    # 최종 본문에 남은 유효 cite를 순서대로 추출해 코드가 메타데이터를 채운다
    cited_in_body = [m.group(0) for m in CITE_RE.finditer(body) if m.group(0) in lines]
    cites_out: list[dict[str, Any]] = []
    for cite in dict.fromkeys(cited_in_body):
        line = lines[cite]
        cites_out.append(
            {
                "cite": cite,
                "cardId": line["cardId"],
                "label": evidence_label(line),
                "source": line["source"],
                "publishedDate": line["publishedDate"],
            }
        )

    return {
        "schemaVersion": SCHEMA_VERSION,
        "summary": {
            "title": title,
            "body": body,
            "cites": cites_out,
        },
        "meta": {
            "usedCardIds": used_card_ids,
            "expandedSourceCardIds": expanded_source_card_ids,
            "skippedCards": skipped,
            "droppedCites": dropped_cites,
            "blankedSentences": blanked_sentences,
            "dataVersionId": data_version_id,
            "warnings": list(dict.fromkeys(warnings)),
        },
    }
