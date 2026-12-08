"""④ verify: 정리 초안의 cite와 숫자를 근거 줄·사실과 대조한다(docs/ai/agent-summary.md 6장 ④).

숫자는 그 항목·문장이 **실제로 인용한 근거**와만 대조한다. 고른 근거 전체와 대조하면 다른 회사·다른 셀의 값을
엉뚱한 cite에 붙여도 통과하기 때문이다.
- 주장(claims): 항목의 cite가 가리키는 근거 줄과 그 cite로 만든 계산 사실의 숫자만. 남은 cite가 없으면 뺀다.
- 제목(title): 카드 머리 한 줄에 들어가야 한다. 비었거나 TITLE_MAX자를 넘거나 근거에 없는 숫자가 있으면
  자르지 않고 코드가 회사·계정 이름으로 다시 만든다.
- 본문(body): 마크다운 기호(머리 줄, 목록 기호, 굵게, 표)를 지운 문단으로 돌려준다. 구역 제목은 화면이 그린다.
  문장마다 그 문장의 cite로 같은 확인을 한다. cite를 달았는데 모두 근거 범위 밖이면 그 문장을 뺀다.
  cite 없이 숫자를 쓴 문장도 뺀다. cite 없는 `(메모)` 문장만 메모 숫자를 허용한다.
- 계산 사실(증감·회사 간 차이)의 숫자는 계산에 쓴 근거 cite를 모두 인용했을 때만 허용한다.
- 빈 곳(gaps): 사실 칸이 아니므로 고른 근거 전체·메모·사용자가 지시에 적은 숫자까지 허용한다.
- 음수 근거는 부호·감소 표현·손실 표현이 있을 때만 맞는 것으로 본다(-10을 "10"으로 쓰면 다르다).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from typing import Any

from analysis.common import evidence_label
from job_shell.jobs.pipeline import PipelineError
from prediction.pipeline import _same_direction, _same_period, numbers

from summary.charts import DROPPED_WARNING as CHART_DROPPED_WARNING
from summary.compute import period_text
from summary.write import EvidencePoint, SummaryDraft

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1
EMPTY_AFTER_VERIFY_MESSAGE = "근거로 확인되는 정리를 만들지 못했습니다."
MAX_CLAIMS = 7
MAX_GAPS = 5
# 카드 머리 한 줄(화면 #628)에 말줄임 없이 들어가는 길이
TITLE_MAX = 24
TITLE_SUFFIX = "정리"

CITE_RE = re.compile(r"\[[^\[\]\s]+\]")
LEADING_CITES_RE = re.compile(r"^((?:\[[^\[\]\s]+\]\s*)+)(.*)$", re.S)
UNIT_PARTICLE_RE = re.compile(r"(\d)\s*(조원|십억원|백만원|천원|억원|원|개|건|명)(?=[가-힣])")
MD_HEADER_RE = re.compile(r"^\s*#{1,6}\s")
MD_EMPHASIS_RE = re.compile(r"\*\*|__|`")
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
# 감소 표현. 계산한 증감(-11.6)은 "11.6억원, 3.7% 감소했다"처럼 감소 표현이 숫자와 떨어져 있어도 맞는 것으로 본다
DECREASE_RE = re.compile(r"역성장|감소|하락|줄|축소|악화|감익")
# 공시·발행일로 적은 날짜. 숫자 검사(numbers)는 날짜를 보지 않으므로 인용한 근거의 publishedDate와 따로 대조한다.
# 기간 끝(2025년 12월 31일 기준 등)은 공시일이 아니므로 공시·발행·접수·제출 표현이 바로 붙은 날짜만 본다
_DATE = r"(\d{4})\s*(?:-|\.|/|년)\s*(\d{1,2})\s*(?:-|\.|/|월)\s*(\d{1,2})\s*일?"
DATE_RE = re.compile(_DATE)
PUB_DATE_RE = re.compile(rf"(?:공시|발행|접수|제출)[일자]?\S{{0,3}}\s*{_DATE}|{_DATE}[^\d\n]{{0,6}}?(?:공시|발행|접수|제출)")
# "590.7억원으로 늘었다"는 시점 값(~으로), "590.7억원 늘었다"는 증감 금액(~만큼)이다.
# 비교 기준("620.0억원보다 줄었다", "620.0억원에서 줄었다")도 시점 값이다
TO_LEVEL_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(?:조원|십억원|백만원|천원|억원|원|%p|%)?\s*(?:으로|로|보다|에서)")


# 숫자 뒤 괄호에 적은 기간("39,779.2억원(3Q25)에서"). 공유 함수 numbers()는 숫자 앞의 기간을 먼저 보므로,
# 뒤따르는 숫자가 이 괄호 기간을 자기 것으로 읽는다. 검사 전에 기간을 그 숫자 앞으로 옮긴다
PAREN_PERIOD_RE = re.compile(
    r"(\d[\d,]*(?:\.\d+)?\s*(?:조원|십억원|백만원|천원|억원|원|%p|%)?)\s*"
    r"\(\s*(\d{4}Q[1-4]|[1-4]Q\d{2}|\d{4}\s*년(?:\s*[1-4]\s*분기)?)\s*\)")


def _for_check(text: str) -> str:
    """숫자 검사용 전처리: cite·회사 수 표기를 제거하고 금액·개수 단위 뒤 조사를 띄운다.
    기간 표기(4Q25, 2026년 1분기 등)는 prediction.pipeline.numbers()의 기간 매칭(#364)을 위해 보존한다.
    """
    cleaned = COMPANY_COUNT_RE.sub("사", CITE_RE.sub(" ", text))
    cleaned = PAREN_PERIOD_RE.sub(r"\2 \1", cleaned)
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
      시점 값 590.7을 "전년 대비 590.7억원 늘었다"로 쓰면 다르다."""
    text = _for_check(segment)
    loss = bool(LOSS_RE.search(text))
    decrease = bool(DECREASE_RE.search(text))
    # "~으로"·"~보다"·"~에서" 바로 뒤에 쉼표를 넣어 그 자리의 숫자에는 뒤따르는 증감 표현이 붙지 않게 한다(numbers()는 쉼표에서 끊는다).
    # 값 집합으로 예외를 두면 같은 값의 다른 숫자("…10억원으로 기록됐고 10억원 증가")까지 풀린다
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

    def missing_inputs(self, text: str, cites: set[str]) -> list[str]:
        """글이 계산 사실의 숫자(증감·증감률·회사 간 차이)를 쓰면서 그 사실의 입력 cite를 일부만 달았을 때,
        빠진 입력 cite. 빠진 cite를 코드가 채워 독자가 두 값을 모두 따라갈 수 있게 한다. 채운 뒤에도 숫자 검사는 그대로 한다
        (값·단위·방향·기간이 다르면 빠진다). 입력을 하나도 달지 않은 사실은 채우지 않는다."""
        written = {n[1] for n in numbers(_for_check(text))}
        extra: list[str] = []
        for fact, nums in self.facts:
            inputs = list(fact.get("inputs") or [fact["cite"]])
            if not set(inputs) & cites or set(inputs) <= cites:
                continue
            # 계산해서 나온 숫자(증감·증감률·차이)를 썼을 때만 채운다. 인용하지 않은 입력의 값(다른 기간·다른 회사의 시점 값)까지
            # 풀면 KT cite에 SKT 값을 붙인 글이 통과한다
            # 값으로만 견준다(사실 글과 근거 줄은 같은 값의 단위·기간·방향 표기가 다를 수 있다). 단위·방향은 뒤의 숫자 검사가 본다
            own = {n[1] for n in nums} - {n[1] for c in inputs for n in self.by_cite.get(c, set())}
            if written & own:
                extra += [c for c in inputs if c not in cites and c not in extra]
        return extra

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
    if valid:
        # 계산 사실의 입력 cite를 일부만 단 문장은 빠진 cite를 문장 끝에 채운다
        extra = allowed.missing_inputs(cleaned, valid)
        if extra:
            valid |= set(extra)
            m = re.search(r"[.!?。]$", cleaned)
            cleaned = f"{cleaned[:m.start()] if m else cleaned} {' '.join(extra)}{m.group() if m else ''}"
    nums = allowed.for_cites(valid) if valid else (memo_nums if "(메모)" in sentence else set())
    ok = cleaned and _passes(cleaned, nums, allowed.changes) and allowed.dates_ok(cleaned, valid)
    if not ok and cleaned:
        log.info("정리 본문 문장을 뺐습니다(숫자·날짜가 인용한 근거와 다름): %s", cleaned[:160])
    return (cleaned if ok else None), dropped


def _verify_body(body: str, valid_cites: set[str], allowed: _Allowed, memo_nums: set) -> tuple[str, int, int]:
    """본문을 문단·문장 단위로 확인하고 마크다운 기호 없는 글로 돌려준다(문단 사이는 빈 줄).
    머리 줄(`## …`)·구분선·표 구분 줄은 버린다. 구역 제목은 화면이 claims·body·gaps 칸으로 그린다.
    목록 기호와 굵게·코드 표시는 지우고 글만 남긴다. 표 행은 칸을 띄어 쓴 한 문장으로 본다."""
    dropped_cites = 0
    blanked = 0
    paragraphs: list[list[str]] = [[]]

    raw_lines = body.splitlines()
    for i, raw_line in enumerate(raw_lines):
        if not raw_line.strip():
            paragraphs.append([])
            continue
        if MD_HR_RE.match(raw_line) or MD_TABLE_SEP_RE.match(raw_line) or MD_HEADER_RE.match(raw_line):
            continue
        if i + 1 < len(raw_lines) and MD_TABLE_SEP_RE.match(raw_lines[i + 1]):
            continue  # 표 머리 행(칸 이름)
        line = MD_EMPHASIS_RE.sub("", raw_line)
        lst = MD_LIST_PREFIX_RE.match(line)
        if lst:
            line = line[lst.end():]
        if line.strip().startswith("|") and line.strip().endswith("|"):
            sentences = [" ".join(c.strip() for c in line.strip().strip("|").split("|") if c.strip())]
        else:
            sentences = _split_sentences(line)
        for sentence in sentences:
            s, d = _check_sentence(sentence, valid_cites, allowed, memo_nums)
            dropped_cites += d
            if s:
                paragraphs[-1].append(s)
            else:
                blanked += 1

    return "\n\n".join(" ".join(p) for p in paragraphs if p), dropped_cites, blanked


def _fallback_title(cited: list[dict[str, Any]]) -> str:
    """인용한 근거 줄의 회사·계정 이름으로 만든 제목. 길면 이름 수를 줄인다(글자를 자르지 않는다)."""
    companies = list(dict.fromkeys(ln["company"] for ln in cited if ln.get("company")))
    labels = list(dict.fromkeys(ln["label"] for ln in cited if ln.get("label") and ln.get("value") is not None))
    for n_co, n_label in ((3, 2), (2, 2), (2, 1), (1, 1), (3, 0), (1, 0)):
        names = [p for p in ("·".join(companies[:n_co]), "·".join(labels[:n_label])) if p]
        title = " ".join([*names, TITLE_SUFFIX])
        # 계정 이름에 숫자가 든 경우(주석 번호 등)는 숫자 검사를 거치지 않은 값이라 쓰지 않는다
        if names and len(title) <= TITLE_MAX and not numbers(_for_check(title)):
            return title
    return f"근거 {TITLE_SUFFIX}"


def _verify_title(raw: str, cited: list[dict[str, Any]], allowed: _Allowed) -> tuple[str, bool]:
    """(제목, LLM이 쓴 제목을 썼는지). 한 줄, TITLE_MAX자 이하, 숫자는 고른 근거에 있는 것만."""
    title = _tidy(MD_EMPHASIS_RE.sub("", CITE_RE.sub(" ", raw)).lstrip("#-* ")) if "\n" not in raw.strip() else ""
    if title and len(title) <= TITLE_MAX and _passes(title, allowed.everything(), allowed.changes):
        return title, True
    return _fallback_title(cited), False


def _verify_points(points: list[EvidencePoint], valid_cites: set[str], allowed: _Allowed) -> tuple[list[dict[str, Any]], int, int, list[int], list[str]]:
    """주장 항목: 문장 안의 cite는 cites로 옮기고, 남은 cite가 없거나 그 cite의 숫자와 맞지 않으면 항목을 뺀다."""
    kept: list[dict[str, Any]] = []
    kept_from: list[int] = []  # 남은 항목의 초안 순번(차트의 claimIndexes를 다시 매기는 데 쓴다)
    dropped_notes: list[str] = []
    dropped_cites = 0
    dropped_items = 0
    for i, p in enumerate(points):
        raw_cites = list(dict.fromkeys([*p.cites, *CITE_RE.findall(p.text)]))
        cites = [c for c in raw_cites if c in valid_cites]
        dropped_cites += len(raw_cites) - len(cites)
        text = _tidy(CITE_RE.sub(" ", p.text))
        if cites:
            cites += allowed.missing_inputs(text, set(cites))  # 계산 사실의 입력 cite를 일부만 달았으면 채운다
        reason = ("빈 문장" if not text else "유효한 cite 없음" if not cites
                  else "숫자가 인용한 근거와 다름" if not _passes(text, allowed.for_cites(set(cites)), allowed.changes)
                  else "공시일이 인용한 근거와 다름" if not allowed.dates_ok(text, set(cites)) else None)
        if reason:
            # 왜 빠졌는지 나중에 볼 수 있게 남긴다. 주장은 고른 공시 근거를 옮긴 글이다
            log.info("정리 주장을 뺐습니다(%s): %s", reason, text[:160])
            dropped_items += 1
            dropped_notes.append(f"{text} → {reason}")
            continue
        kept.append({"text": text, "cites": cites})
        kept_from.append(i)
    return kept, dropped_cites, dropped_items, kept_from, dropped_notes


def verify(
    draft: SummaryDraft,
    *,
    lines: dict[str, dict[str, Any]],
    facts: list[dict[str, Any]],
    memos: list[dict[str, Any]],
    instruction: str,
    used_card_ids: list[str],
    expanded_source_card_ids: list[str],
    skipped: list[dict[str, str]],
    warnings: list[str],
    data_version_id: int | None,
    prompt_hash: str,
    charts: list[dict[str, Any]] | None = None,
    dropped_charts: int = 0,
    on_all_claims_dropped: Callable[[list[str]], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """초안을 확인하고 계약 7.3 모양의 결과 dict를 돌려준다. 확인을 통과한 주장은 앞에서 MAX_CLAIMS개, 빈 곳은 MAX_GAPS개만 남기고 자른 수는 droppedItems에 센다."""
    valid_cites = set(lines)
    allowed = _Allowed(lines, facts)
    # 메모의 출처 이름(where)도 메모 문장에 함께 옮겨질 수 있어 허용한다
    memo_nums = _nums([m[k] for m in memos for k in ("text", "where") if m.get(k)])
    gap_allowed = allowed.everything() | memo_nums | _nums([instruction])
    # 빈 곳에 적은 공시·발행일: 고른 근거의 공시일이거나 메모·지시에 실제로 적힌 날짜만
    gap_dates = set(allowed.published.values()) | _all_dates(
        " ".join([instruction, *(m.get("text") or "" for m in memos)]))

    claims, dropped_cites, dropped_items, kept_from, dropped_notes = _verify_points(draft.claims, valid_cites, allowed)
    new_index = {old: new for new, old in enumerate(kept_from[:MAX_CLAIMS])}
    # 상한으로 자른 항목도 뺀 수에 센다. 지시와 어긋나는 사실이 뒤쪽에서 흔적 없이 사라지지 않게 한다
    dropped_items += max(0, len(claims) - MAX_CLAIMS)
    claims = claims[:MAX_CLAIMS]

    gaps: list[str] = []
    for g in draft.gaps:
        text = _tidy(CITE_RE.sub(" ", g))
        if text and _passes(text, gap_allowed, allowed.changes) and _pub_dates(text) <= gap_dates:
            gaps.append(text)
        elif text:
            dropped_items += 1
    dropped_items += max(0, len(gaps) - MAX_GAPS)
    gaps = gaps[:MAX_GAPS]

    body, dc_b, blanked = _verify_body(draft.body, valid_cites, allowed, memo_nums)

    # 초안의 주장이 하나도 남지 않았으면 한 번 다시 쓰게 한다(pipeline). 이유를 함께 넘긴다
    if draft.claims and not claims and on_all_claims_dropped is not None:
        return on_all_claims_dropped(dropped_notes)

    # 빈 곳만 남은 결과는 정리가 아니다
    if not (claims or body):
        raise PipelineError(EMPTY_AFTER_VERIFY_MESSAGE)

    # cite 메타와 회사·태그는 LLM이 아니라 코드가 근거 줄에서 채운다
    ordered = [*(c for p in claims for c in p["cites"]), *CITE_RE.findall(body)]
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
    subject = [lines[c] for c in dict.fromkeys(ordered) if c in lines]
    title, title_from_llm = _verify_title(draft.title, subject, allowed)

    # 차트의 주장 순번을 남은 주장 기준으로 다시 매긴다. 그 차트의 회사를 근거로 인용한 주장에만 잇고,
    # 이어진 주장이 하나도 남지 않은 차트는 버린다(SKT 주장에 LGU+ 차트가 붙지 않게)
    charts_out: list[dict[str, Any]] = []
    for chart in charts or []:
        indexes = sorted({new_index[i] for i in chart["claimIndexes"] if i in new_index})
        indexes = [i for i in indexes
                   if any(lines[c].get("company") == chart["args"]["company"] for c in claims[i]["cites"])]
        if indexes:
            charts_out.append({**chart, "key": f"ch{len(charts_out) + 1}", "claimIndexes": indexes})
        else:
            dropped_charts += 1
    if dropped_charts:
        warnings = [*warnings, CHART_DROPPED_WARNING]
    companies = sorted({ln["company"] for ln in subject if ln.get("company")})
    tags = sorted({t for ln in subject for t in ln.get("tags") or []})

    return {
        "schemaVersion": SCHEMA_VERSION,
        "summary": {
            "title": title,
            "claims": claims,
            "body": body,
            "gaps": gaps,
            "charts": charts_out,
            "companies": companies,
            "tags": tags,
            "cites": cites_out,
        },
        "meta": {
            "usedCardIds": used_card_ids,
            "expandedSourceCardIds": expanded_source_card_ids,
            "skippedCards": skipped,
            "droppedCites": dropped_cites + dc_b,
            "droppedItems": dropped_items,
            "blankedSentences": blanked,
            "dataVersionId": data_version_id,
            "titleRewritten": not title_from_llm,
            "droppedCharts": dropped_charts,
            "promptHash": prompt_hash,
            "warnings": list(dict.fromkeys(warnings)),
        },
    }
