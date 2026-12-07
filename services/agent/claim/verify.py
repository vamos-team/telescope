"""④ verify: 주장 초안의 cite와 숫자를 근거 줄·사실과 대조한다(docs/ai/agent-claim.md 6장 ④).

숫자는 그 항목·문장이 **실제로 인용한 근거**와만 대조한다. 고른 근거 전체와 대조하면 다른 회사·다른 셀의 값을
엉뚱한 cite에 붙여도 통과하기 때문이다.
- 뒷받침·반대(support·against): 항목의 cite가 가리키는 근거 줄과 그 cite로 만든 계산 사실의 숫자만. 남은 cite가 없으면 뺀다.
- 단락(body): 문장마다 그 문장의 cite로 같은 확인을 한다. cite를 달았는데 모두 근거 범위 밖이면 그 문장을 뺀다.
  cite 없이 숫자를 쓴 문장도 뺀다. cite 없는 `(메모)` 문장만 메모 숫자를 허용한다.
- 계산 사실(증감·회사 간 차이)의 숫자는 계산에 쓴 근거 cite를 모두 인용했을 때만 허용한다.
- 주장 문장(statement)·빈 곳(gaps): 사실 칸이 아니므로 고른 근거 전체·메모·사용자가 적은 숫자까지 허용한다.
- 음수 근거는 부호·감소 표현·손실 표현이 있을 때만 맞는 것으로 본다(-10을 "10"으로 쓰면 다르다).
"""

from __future__ import annotations

import re
from typing import Any

from analysis.common import evidence_label
from job_shell.jobs.pipeline import PipelineError
from prediction.pipeline import _same_direction, _same_period, numbers

from claim.compute import period_text
from claim.write import ClaimDraft, EvidencePoint

SCHEMA_VERSION = 1
STATEMENT_UNSUPPORTED_MESSAGE = "주장 문장에 근거·요청에 없는 숫자가 들어가 주장을 만들지 못했습니다. 다시 시도해 주세요."
EMPTY_AFTER_VERIFY_MESSAGE = "근거로 확인되는 주장을 만들지 못했습니다."

CITE_RE = re.compile(r"\[[^\[\]\s]+\]")
LEADING_CITES_RE = re.compile(r"^((?:\[[^\[\]\s]+\]\s*)+)(.*)$", re.S)
UNIT_PARTICLE_RE = re.compile(r"(\d)\s*(조원|십억원|백만원|천원|억원|원|개|건|명)(?=[가-힣])")
MD_HEADER_PREFIX_RE = re.compile(r"^(\s*#{1,6}\s+)(?:\d+[.)]\s*)?")
MD_LIST_PREFIX_RE = re.compile(r"^(\s*(?:[-*+]|\d+[.)])\s+)")
MD_HR_RE = re.compile(r"^\s*(?:[-*_]\s*){3,}$")
MD_TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-+:?\s*\|)+\s*:?-+:?\s*\|?\s*$")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。])\s+")
# '통신 3사'·'2사' 같은 회사 수 표기. 값이 아니라 대상 범위라 숫자 검사에서 뺀다
# ponytail: 2~4사만 본다. 회사 수가 늘면 범위를 넓힌다
COMPANY_COUNT_RE = re.compile(r"(?<![\d.,])[2-4]사(?!업)")
# 음수 근거를 부호 없이 쓸 때 손실임을 밝히는 표현
# ponytail: 문장 단위로 본다(숫자마다 잇지 않음). 한 문장에 손익이 섞인 글이 많아지면 숫자 주변으로 좁힌다
# 단어 안의 일부("실적자료"의 적자, "누적자산")는 손실 표현이 아니다. 앞에 다른 한글이 붙지 않은 말만 본다(앞말은 영업·순 등만 허용)
LOSS_RE = re.compile(r"(?<![가-힣])(?:영업|순|당기순|세전|분기|연간)?(?:손실|적자)|(?<![가-힣])마이너스")
# 감소 표현. 계산한 증감(-11.6)은 "11.6십억원, 3.7% 감소했다"처럼 감소 표현이 숫자와 떨어져 있어도 맞는 것으로 본다
DECREASE_RE = re.compile(r"역성장|감소|하락|줄|축소|악화|감익")
# "590.7십억원으로 늘었다"는 시점 값(~으로), "590.7십억원 늘었다"는 증감 금액(~만큼)이다
# 공시·발행일로 적은 날짜. 숫자 검사(numbers)는 날짜를 보지 않으므로 인용한 근거의 publishedDate와 따로 대조한다.
# 기간 끝(2025년 12월 31일 기준 등)은 공시일이 아니므로 공시·발행·접수·제출 표현이 바로 붙은 날짜만 본다
_DATE = r"(\d{4})\s*(?:-|\.|/|년)\s*(\d{1,2})\s*(?:-|\.|/|월)\s*(\d{1,2})\s*일?"
DATE_RE = re.compile(_DATE)
PUB_DATE_RE = re.compile(rf"(?:공시|발행|접수|제출)[일자]?\S{{0,3}}\s*{_DATE}|{_DATE}[^\d\n]{{0,6}}?(?:공시|발행|접수|제출)")
TO_LEVEL_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(?:조원|십억원|백만원|천원|억원|원|%p|%)?\s*(?:으로|로)")


def _for_check(text: str) -> str:
    """숫자 검사용 전처리: cite·회사 수 표기를 제거하고 금액·개수 단위 뒤 조사를 띄운다.
    기간 표기(4Q25, 2026년 1분기 등)는 prediction.pipeline.numbers()의 기간 매칭(#364)을 위해 보존한다.
    """
    cleaned = COMPANY_COUNT_RE.sub("사", CITE_RE.sub(" ", text))
    # 공시·발행일은 dates_ok가 따로 대조하므로 숫자 검사에서 뺀다. 나머지 날짜(기간 끝)는 분기 표기로 바꿔 기간 대조(#364)에 쓴다
    cleaned = PUB_DATE_RE.sub(lambda m: DATE_RE.sub(" ", m.group(0)), cleaned)
    cleaned = DATE_RE.sub(lambda m: f"{(int(m.group(2)) - 1) // 3 + 1}Q{m.group(1)[2:]}", cleaned)
    return UNIT_PARTICLE_RE.sub(r"\1\2 ", cleaned)


def _tidy(text: str) -> str:
    out = re.sub(r"[ \t]{2,}", " ", text)
    out = re.sub(r" +([.,!?;:])", r"\1", out)
    return out.strip()


def _nums(texts: list[str]) -> set:
    return set().union(*(numbers(_for_check(t)) for t in texts)) if texts else set()


def _passes(segment: str, allowed: set, changes: frozenset | set = frozenset()) -> bool:
    """글의 숫자가 모두 허용 숫자에 있는지. 값·단위·방향·기간이 같아야 한다. 공유 함수 numbers()가 놓치는 두 경우를 더 막는다.
    - 부호로 적힌 음수 근거는 부호나 방향 표현 없이 쓸 수 없다. 음수 시점 값(-10.0)은 손실 표현이, 계산한 증감(`changes`)은
      문장 안의 감소 표현이 있으면 된다.
    - 증감 표현이 붙은 숫자는 "~으로"(시점 값)가 아니면 증감 금액이므로, 방향이 있는 근거(계산한 증감·증감률)와만 맞춘다.
      시점 값 590.7을 "전년 대비 590.7십억원 늘었다"로 쓰면 다르다."""
    text = _for_check(segment)
    loss = bool(LOSS_RE.search(text))
    decrease = bool(DECREASE_RE.search(text))
    # "~으로" 바로 뒤에 쉼표를 넣어 그 자리의 숫자에는 뒤따르는 증감 표현이 붙지 않게 한다(numbers()는 쉼표에서 끊는다).
    # 값 집합으로 예외를 두면 같은 값의 다른 숫자("…10십억원으로 기록됐고 10십억원 증가")까지 풀린다
    text = TO_LEVEL_RE.sub(lambda m: m.group(0) + ",", text)
    return all(
        any(v == av and (u is None or u == au) and _same_direction(d, ex, ad) and _same_period(p, ap)
            and not (ad == "-" and aex and d is None and not loss
                     and not (decrease and (ad, av, au, aex, ap) in changes))
            and not (d is not None and ad is None)
            for ad, av, au, aex, ap in allowed)
        for d, v, u, ex, p in numbers(text)
    )


def _iso(y: str, mo: str, d: str) -> str:
    return f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"


def _all_dates(text: str) -> set[str]:
    return {_iso(*m.groups()) for m in DATE_RE.finditer(text)}


def _pub_dates(text: str) -> set[str]:
    out = set()
    for m in PUB_DATE_RE.finditer(text):
        y, mo, d = (g for g in m.groups() if g is not None)
        out.add(_iso(y, mo, d))
    return out


class _Allowed:
    """cite별 허용 숫자. 항목·문장이 인용한 cite로만 숫자를 허용한다."""

    def __init__(self, lines: dict[str, dict[str, Any]], facts: list[dict[str, Any]]):
        self.by_cite = {}
        self.growth: set = set()
        for cite, line in lines.items():
            texts = [f"{period_text(line['period']) + ' ' if line.get('period') else ''}{evidence_label(line)}"]
            if line.get("text"):
                texts.append(line["text"])
            if "성장률" in str(line.get("label")) and line.get("value") is not None:
                # 성장률 점(대시보드)은 값 자체가 증감률이라 "3.2% 증가"로 쓸 수 있게 부호를 붙인 형태도 허용한다
                # 기간을 붙여 다른 연도 성장률로 바꿔 쓴 글은 걸리게 한다
                prefix = f"{period_text(line['period'])} " if line.get("period") else ""
                growth = f"{prefix}{'+' if line['value'] >= 0 else ''}{line['value']}{line['unit']}"
                texts.append(growth)
                self.growth |= _nums([growth])
            self.by_cite[cite] = _nums(texts)
        self.facts = [(f, _nums([f["text"]])) for f in facts if f.get("text")]
        # 계산한 증감·증감률(부호가 붙은 숫자). 시점 값과 달리 감소 표현이 숫자와 떨어져 있어도 된다
        self.changes = {n for _, nums in self.facts for n in nums if n[0] is not None and n[3]} | self.growth
        self.published = {cite: line.get("publishedDate") for cite, line in lines.items()}

    def dates_ok(self, text: str, cites: set[str]) -> bool:
        """글에 적은 공시·발행일이 모두 인용한 근거의 공시일인지."""
        return _pub_dates(text) <= {self.published.get(c) for c in cites}

    def for_cites(self, cites: set[str]) -> set:
        out = set().union(*(self.by_cite.get(c, set()) for c in cites)) if cites else set()
        for fact, nums in self.facts:
            # 계산 사실은 계산에 쓴 근거를 모두 인용해야 쓸 수 있다. 독자가 cite를 따라가 두 값을 모두 확인할 수 있어야 한다
            if set(fact.get("inputs") or [fact["cite"]]) <= cites:
                out |= nums
        return out

    def everything(self) -> set:
        return self.for_cites(set(self.by_cite))


def _split_sentences(text: str) -> list[str]:
    """문장으로 나누되, 마침표 뒤에 따로 붙은 cite(`…줄었다. [cite]`)는 앞 문장에 붙인다."""
    out: list[str] = []
    for part in SENTENCE_SPLIT_RE.split(text.strip()):
        m = LEADING_CITES_RE.match(part)
        if m and out:
            out[-1] = f"{out[-1]} {m.group(1).strip()}"
            part = m.group(2)
        if part.strip():
            out.append(part.strip())
    return out


def _check_sentence(sentence: str, valid_cites: set[str], allowed: _Allowed, memo_nums: set) -> tuple[str | None, int]:
    """(남길 문장 또는 None, 지운 cite 수). 문장의 cite로 숫자를 확인한다."""
    raw = CITE_RE.findall(sentence)
    valid = {c for c in raw if c in valid_cites}
    dropped = len(raw) - len([c for c in raw if c in valid_cites])
    cleaned = _tidy(CITE_RE.sub(lambda m: m.group(0) if m.group(0) in valid_cites else "", sentence))
    if raw and not valid:
        return None, dropped  # 근거라며 단 cite가 모두 범위 밖이면 그 사실을 믿을 수 없다
    # 메모 숫자는 cite 없는 (메모) 문장에만 허용한다. 공시 cite가 달린 문장에 메모 숫자를 쓰면 공시가 그 숫자의 출처처럼 보인다
    nums = allowed.for_cites(valid) if valid else (memo_nums if "(메모)" in sentence else set())
    ok = cleaned and _passes(cleaned, nums, allowed.changes) and allowed.dates_ok(cleaned, valid)
    return (cleaned if ok else None), dropped


def _verify_body(body: str, valid_cites: set[str], allowed: _Allowed, memo_nums: set) -> tuple[str, int, int]:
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
            row, d = _check_sentence(raw_line, valid_cites, allowed, memo_nums)
            dropped_cites += d
            if row:
                out_lines.append(row)
            else:
                blanked += 1
            continue

        prefix, rest = "", raw_line
        hdr = MD_HEADER_PREFIX_RE.match(raw_line)
        lst = MD_LIST_PREFIX_RE.match(raw_line)
        if hdr:
            prefix, rest = raw_line[: hdr.end()], raw_line[hdr.end():]
        elif lst:
            prefix, rest = lst.group(1), raw_line[lst.end():]

        kept: list[str] = []
        for sentence in _split_sentences(rest):
            s, d = _check_sentence(sentence, valid_cites, allowed, memo_nums)
            dropped_cites += d
            if s:
                kept.append(s)
            else:
                blanked += 1
        if kept:
            out_lines.append(f"{prefix}{' '.join(kept)}")

    normalized: list[str] = []
    for ln in out_lines:
        if not ln and (not normalized or not normalized[-1]):
            continue
        normalized.append(ln)
    return "\n".join(normalized).strip(), dropped_cites, blanked


def _verify_points(points: list[EvidencePoint], valid_cites: set[str], allowed: _Allowed) -> tuple[list[dict[str, Any]], int, int]:
    """뒷받침·반대 항목: 문장 안의 cite는 cites로 옮기고, 남은 cite가 없거나 그 cite의 숫자와 맞지 않으면 항목을 뺀다."""
    kept: list[dict[str, Any]] = []
    dropped_cites = 0
    dropped_items = 0
    for p in points:
        raw_cites = list(dict.fromkeys([*p.cites, *CITE_RE.findall(p.text)]))
        cites = [c for c in raw_cites if c in valid_cites]
        dropped_cites += len(raw_cites) - len(cites)
        text = _tidy(CITE_RE.sub(" ", p.text))
        if (not text or not cites or not _passes(text, allowed.for_cites(set(cites)), allowed.changes)
                or not allowed.dates_ok(text, set(cites))):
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
    valid_cites = set(lines)
    allowed = _Allowed(lines, facts)
    # 메모의 출처 이름(where)도 메모 문장에 함께 옮겨질 수 있어 허용한다
    memo_nums = _nums([m[k] for m in memos for k in ("text", "where") if m.get(k)])
    claim_allowed = allowed.everything() | memo_nums | _nums([user_prompt])
    # 주장·빈 곳에 적은 공시·발행일: 고른 근거의 공시일이거나 메모·요청에 실제로 적힌 날짜만
    claim_dates = set(allowed.published.values()) | _all_dates(
        " ".join([user_prompt, *(m.get("text") or "" for m in memos)]))

    def claim_ok(text: str) -> bool:
        return _passes(text, claim_allowed, allowed.changes) and _pub_dates(text) <= claim_dates

    statement = _tidy(CITE_RE.sub(" ", draft.statement))
    if not statement or not claim_ok(statement):
        raise PipelineError(STATEMENT_UNSUPPORTED_MESSAGE)

    support, dc_s, di_s = _verify_points(draft.support, valid_cites, allowed)
    against, dc_a, di_a = _verify_points(draft.against, valid_cites, allowed)

    gaps: list[str] = []
    dropped_gaps = 0
    for g in draft.gaps:
        text = _tidy(CITE_RE.sub(" ", g))
        if text and claim_ok(text):
            gaps.append(text)
        elif text:
            dropped_gaps += 1

    body, dc_b, blanked = _verify_body(draft.body, valid_cites, allowed, memo_nums)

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
