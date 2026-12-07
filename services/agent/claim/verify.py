"""④ verify: 주장 초안의 cite와 숫자를 근거 줄·사실과 대조한다(docs/ai/agent-claim.md 6장 ④).

칸마다 허용하는 숫자가 다르다.
- 뒷받침·반대(support·against): 근거 줄·사실의 숫자만. 남은 cite가 없으면 그 항목을 뺀다.
- 주장 문장(statement)·빈 곳(gaps): 근거 줄·사실·메모 숫자에 사용자가 적은 방향의 숫자까지. 주장은 사용자의 것이기 때문이다.
- 단락(body): 근거 줄·사실의 숫자만. `(메모)`가 붙은 문장만 메모 숫자를 허용한다. 맞지 않는 문장만 지운다.
"""

from __future__ import annotations

import re
from typing import Any

from analysis.common import evidence_label, quarter_label
from job_shell.jobs.pipeline import PipelineError
from prediction.pipeline import numbers, unsupported

from claim.write import ClaimDraft, EvidencePoint

SCHEMA_VERSION = 1
STATEMENT_UNSUPPORTED_MESSAGE = "주장 문장에 근거·요청에 없는 숫자가 들어가 주장을 만들지 못했습니다. 다시 시도해 주세요."
EMPTY_AFTER_VERIFY_MESSAGE = "근거로 확인되는 주장을 만들지 못했습니다."

CITE_RE = re.compile(r"\[[^\[\]\s]+\]")
UNIT_PARTICLE_RE = re.compile(r"(\d)\s*(조원|십억원|백만원|천원|억원|원|개|건|명)(?=[가-힣])")
MD_HEADER_PREFIX_RE = re.compile(r"^(\s*#{1,6}\s+)(?:\d+[.)]\s*)?")
MD_LIST_PREFIX_RE = re.compile(r"^(\s*(?:[-*+]|\d+[.)])\s+)")
MD_HR_RE = re.compile(r"^\s*(?:[-*_]\s*){3,}$")
MD_TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-+:?\s*\|)+\s*:?-+:?\s*\|?\s*$")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。])\s+")
# '통신 3사'·'2사' 같은 회사 수 표기. 값이 아니라 대상 범위라 숫자 검사에서 뺀다
# ponytail: 2~4사만 본다. 회사 수가 늘면 범위를 넓힌다
COMPANY_COUNT_RE = re.compile(r"(?<![\d.,])[2-4]사(?!업)")


def _for_check(text: str) -> str:
    """숫자 검사용 전처리: cite·회사 수 표기를 제거하고 금액·개수 단위 뒤 조사를 띄운다.
    기간 표기(4Q25, 2026년 1분기 등)는 prediction.pipeline.numbers()의 기간 매칭(#364)을 위해 보존한다.
    """
    cleaned = COMPANY_COUNT_RE.sub("사", CITE_RE.sub(" ", text))
    return UNIT_PARTICLE_RE.sub(r"\1\2 ", cleaned)


def _tidy(text: str) -> str:
    out = re.sub(r"[ \t]{2,}", " ", text)
    out = re.sub(r" +([.,!?;:])", r"\1", out)
    return out.strip()


def _strip_invalid_cites(text: str, valid_cites: set[str]) -> tuple[str, int]:
    dropped = 0

    def repl(match: re.Match[str]) -> str:
        nonlocal dropped
        token = match.group(0)
        if token in valid_cites:
            return token
        dropped += 1
        return ""

    return _tidy(CITE_RE.sub(repl, text)), dropped


def _period_prefix(period: str | None) -> str:
    if not period:
        return ""
    if len(period) == 6 and period[4] == "Q":
        return f"{quarter_label(period)} "
    if len(period) == 4 and period.isdigit():
        return f"{period}년 "
    return f"{period} "


def _nums(texts: list[str]) -> set:
    return set().union(*(numbers(_for_check(t)) for t in texts)) if texts else set()


def _allowed_numbers(
    lines: dict[str, dict[str, Any]],
    facts: list[dict[str, Any]],
    memos: list[dict[str, Any]],
    user_prompt: str,
) -> tuple[set, set, set]:
    """(사실 숫자, 사실+메모 숫자, 사실+메모+사용자 방향 숫자)."""
    fact_texts: list[str] = []
    for line in lines.values():
        fact_texts.append(f"{_period_prefix(line.get('period'))}{evidence_label(line)}")
        if line.get("text"):
            fact_texts.append(line["text"])
    fact_texts.extend(f["text"] for f in facts if f.get("text"))
    # 메모의 출처 이름(where)도 메모 문장에 함께 옮겨질 수 있어 허용한다
    memo_texts = [m[k] for m in memos for k in ("text", "where") if m.get(k)]

    fact_allowed = _nums(fact_texts)
    memo_allowed = fact_allowed | _nums(memo_texts)
    return fact_allowed, memo_allowed, memo_allowed | _nums([user_prompt])


def _passes(segment: str, allowed: set) -> bool:
    return not unsupported(_for_check(segment), allowed)


def _filter_sentences(text: str, fact_allowed: set, memo_allowed: set) -> tuple[str, int]:
    kept: list[str] = []
    blanked = 0
    for sentence in SENTENCE_SPLIT_RE.split(text.strip()):
        s = sentence.strip()
        if not s:
            continue
        if _passes(s, memo_allowed if "(메모)" in s else fact_allowed):
            kept.append(s)
        else:
            blanked += 1
    return " ".join(kept), blanked


def _verify_body(body: str, valid_cites: set[str], fact_allowed: set, memo_allowed: set) -> tuple[str, int, int]:
    """단락을 줄·문장 단위로 확인한다. 마크다운 번호·헤더 번호는 숫자 검사에서 뺀다."""
    dropped_cites = 0
    blanked = 0
    out_lines: list[str] = []

    for raw_line in body.splitlines():
        if not raw_line.strip():
            out_lines.append("")
            continue
        if MD_HR_RE.match(raw_line) or MD_TABLE_SEP_RE.match(raw_line):
            out_lines.append(raw_line)
            continue

        if raw_line.strip().startswith("|") and raw_line.strip().endswith("|"):
            row, d = _strip_invalid_cites(raw_line, valid_cites)
            dropped_cites += d
            if _passes(row, memo_allowed if "(메모)" in row else fact_allowed):
                out_lines.append(row)
            else:
                blanked += 1
            continue

        prefix = ""
        rest = raw_line
        hdr = MD_HEADER_PREFIX_RE.match(raw_line)
        lst = MD_LIST_PREFIX_RE.match(raw_line)
        if hdr:
            prefix, rest = raw_line[: hdr.end()], raw_line[hdr.end():]
        elif lst:
            prefix, rest = lst.group(1), raw_line[lst.end():]

        cleaned, d = _strip_invalid_cites(rest, valid_cites)
        dropped_cites += d
        kept, b = _filter_sentences(cleaned, fact_allowed, memo_allowed)
        blanked += b
        if kept:
            out_lines.append(f"{prefix}{kept}")

    normalized: list[str] = []
    for ln in out_lines:
        if not ln and (not normalized or not normalized[-1]):
            continue
        normalized.append(ln)
    return "\n".join(normalized).strip(), dropped_cites, blanked


def _verify_points(
    points: list[EvidencePoint], valid_cites: set[str], fact_allowed: set
) -> tuple[list[dict[str, Any]], int, int]:
    """뒷받침·반대 항목: 문장 안의 cite는 cites로 옮기고, 남은 cite가 없거나 숫자가 맞지 않으면 항목을 뺀다."""
    kept: list[dict[str, Any]] = []
    dropped_cites = 0
    dropped_items = 0
    for p in points:
        raw_cites = list(dict.fromkeys([*p.cites, *CITE_RE.findall(p.text)]))
        cites = [c for c in raw_cites if c in valid_cites]
        dropped_cites += len(raw_cites) - len(cites)
        text = _tidy(CITE_RE.sub(" ", p.text))
        if not text or not cites or not _passes(text, fact_allowed):
            dropped_items += 1
            continue
        kept.append({"text": text, "cites": cites})
    return kept, dropped_cites, dropped_items


def verify(
    draft: ClaimDraft,
    *,
    lines: dict[str, dict[str, Any]],
    facts: list[dict[str, Any]],
    memos: list[dict[str, Any]],
    user_prompt: str,
    used_card_ids: list[str],
    expanded_source_card_ids: list[str],
    skipped: list[dict[str, str]],
    warnings: list[str],
    data_version_id: int | None,
    prompt_hash: str,
) -> dict[str, Any]:
    """초안을 확인하고 계약 7.3 모양의 결과 dict를 돌려준다."""
    valid_cites = set(lines) | {f["cite"] for f in facts if f.get("cite")}
    fact_allowed, memo_allowed, claim_allowed = _allowed_numbers(lines, facts, memos, user_prompt)

    statement = _tidy(CITE_RE.sub(" ", draft.statement))
    if not statement or not _passes(statement, claim_allowed):
        raise PipelineError(STATEMENT_UNSUPPORTED_MESSAGE)

    support, dc_s, di_s = _verify_points(draft.support, valid_cites, fact_allowed)
    against, dc_a, di_a = _verify_points(draft.against, valid_cites, fact_allowed)

    gaps: list[str] = []
    dropped_gaps = 0
    for g in draft.gaps:
        text = _tidy(CITE_RE.sub(" ", g))
        if text and _passes(text, claim_allowed):
            gaps.append(text)
        elif text:
            dropped_gaps += 1

    body, dc_b, blanked = _verify_body(draft.body, valid_cites, fact_allowed, memo_allowed)

    if not (support or against or gaps or body):
        raise PipelineError(EMPTY_AFTER_VERIFY_MESSAGE)

    # cite 메타와 주장의 회사·태그는 LLM이 아니라 코드가 근거 줄에서 채운다
    ordered = [*(c for p in support for c in p["cites"]), *(c for p in against for c in p["cites"]),
               *CITE_RE.findall(body)]
    cites_out = [
        {
            "cite": c,
            "cardId": lines[c]["cardId"],
            "label": evidence_label(lines[c]),
            "source": lines[c]["source"],
            "publishedDate": lines[c]["publishedDate"],
        }
        for c in dict.fromkeys(ordered)
        if c in lines
    ]
    subject = [lines[c] for p in (*support, *against) for c in p["cites"] if c in lines]
    companies = sorted({ln["company"] for ln in subject if ln.get("company")})
    tags = sorted({t for ln in subject for t in ln.get("tags") or []})

    return {
        "schemaVersion": SCHEMA_VERSION,
        "claim": {
            "statement": statement,
            "support": support,
            "against": against,
            "gaps": gaps,
            "body": body,
            "companies": companies,
            "tags": tags,
            "cites": cites_out,
        },
        "meta": {
            "usedCardIds": used_card_ids,
            "expandedSourceCardIds": expanded_source_card_ids,
            "skippedCards": skipped,
            "droppedCites": dc_s + dc_a + dc_b,
            "droppedItems": di_s + di_a + dropped_gaps,
            "blankedSentences": blanked,
            "dataVersionId": data_version_id,
            "promptHash": prompt_hash,
            "warnings": list(dict.fromkeys(warnings)),
        },
    }
