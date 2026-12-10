"""④ verify: 요약 초안의 cite·숫자·표현을 근거 줄·사실과 대조한다(docs/ai/agent-summary.md 6장 ④).

요약은 고른 근거 카드에 있는 사실만 담는다(#660). 본문(body)은 개조식이다(#775): 한 줄이 사실 하나이고, 그 한 줄을 문장 하나로 본다.
문장(줄)마다 아래를 본다. 하나라도 어긋나면 그 문장을 지운다.
- cite: 고른 근거의 cite가 하나 이상 있어야 한다. 범위 밖 cite(지어낸 ID, 고르지 않은 카드)는 지우고, 남은 cite가 없으면
  숫자가 없어도 문장을 지운다. `(메모)` 문장도 예외가 아니다.
- 의견: 원인 단정·판정·전망·권고 표현(OPINION_RE)이 있으면 지운다. 근거가 말하지 않는 AI의 해석이기 때문이다.
  회사가 제시·발표했다고 밝힌 가이던스 수치 문장의 전망·예상은 예외다(`summary.opinion.opinion`).
- 숫자: 그 문장이 **실제로 인용한 근거**와만 대조한다. 고른 근거 전체와 대조하면 다른 회사·다른 셀의 값을
  엉뚱한 cite에 붙여도 통과하기 때문이다. 계산 사실(증감·회사 간 차이)의 숫자는 계산에 쓴 근거 cite를 모두 인용했을 때만
  허용한다. 음수 근거는 부호·감소 표현·손실 표현이 있을 때만 맞는 것으로 본다(-10을 "10"으로 쓰면 다르다).
본문은 마크다운 기호(머리 줄, 목록 기호, 굵게, 표)를 지운 문단으로 돌려준다(문단 사이는 빈 줄, 문단 안은 줄마다 사실 하나).
인사이트(insights, v3)도 문장마다 같은 cite·숫자·공시일·기간 검사를 한다. 의견 검사만 다르다: 원인 해석은 두고
투자의견·목표가·판정·권고(권고형 시사점 포함)·AI 전망(`summary.opinion.insight_ban`)이 든 문장을 지운다. 인사이트가 모두 지워져도 실패하지 않는다.
인사이트의 문단 번호(paragraph, #775)는 초안 번호를 결과 본문의 문단 번호로 옮기고, 범위 밖이면 칸을 뺀다.
숫자는 본문용 근거 줄과 대조한다. 펼칠 때 뺀 의견 문장(opinion_lines, 같은 cite)의 숫자는 문서가 밝혔다고 적은 문장에서만 허용한다
(증권가 예상치를 실적처럼 적지 못하게).
제목(title)은 LLM에게 받지 않고 본문에 남은 cite의 회사·계정 이름으로 코드가 만든다.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from analysis.common import evidence_label
from job_shell.jobs.pipeline import PipelineError
from prediction.pipeline import _same_direction, _same_period, numbers

from summary.charts import DROPPED_WARNING as CHART_DROPPED_WARNING
from summary.compute import line_period
from summary.opinion import ATTRIBUTED_RE, insight_ban, opinion
from summary.write import COMPANY_ORDER, InsightDraft, SummaryDraft

log = logging.getLogger(__name__)

SCHEMA_VERSION = 3
EMPTY_AFTER_VERIFY_MESSAGE = "근거로 확인되는 요약을 만들지 못했습니다."
INSIGHT_EMPTY_WARNING = "근거로 확인되는 해석을 만들지 못했습니다."
INSIGHT_MAX = 3
NOT_CITED_WARNING = "요약 분량 때문에 {n}장의 카드 내용은 요약에 들어가지 못했습니다."
# 카드 머리 한 줄(화면 #628)에 말줄임 없이 들어가는 길이
TITLE_MAX = 24
TITLE_SUFFIX = "요약"

CITE_RE = re.compile(r"\[[^\[\]\s]+\]")
LEADING_CITES_RE = re.compile(r"^((?:\[[^\[\]\s]+\]\s*)+)(.*)$", re.S)
UNIT_PARTICLE_RE = re.compile(r"(\d)\s*(조원|십억원|백만원|천원|억원|원|개|건|명)(?=[가-힣])")
MD_HEADER_RE = re.compile(r"^\s*#{1,6}\s")
MD_EMPHASIS_RE = re.compile(r"\*\*|__|`")
MD_LIST_PREFIX_RE = re.compile(r"^(\s*(?:[-*+•·]|\d+[.)])\s+)")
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
# 글에 적은 기간 표기(#660). 연·월·일 날짜(2026년 3월 18일)는 기간이 아니다
# 'YYYY년 말'은 연말 시점 값이라 'YYYY년 4분기 말'과 같다
PERIOD_LABEL_RE = re.compile(
    r"(?P<y>\d{4})\s*년(?!\s*\d{1,2}\s*월)(?:\s*(?P<q>[1-4])\s*분기(?:\s*(?P<kind>누적|말))?|\s*(?P<ye>말)(?![가-힣]))?"
    r"|(?<![\dA-Za-z])(?P<sq>[1-4])Q(?P<sy>\d{2})(?![\dA-Za-z])")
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


def _pub_dates(text: str) -> set[str]:
    out = set()
    for m in PUB_DATE_RE.finditer(text):
        y, mo, d = (g for g in m.groups() if g is not None)
        out.add(_iso(y, mo, d))
    return out


def _cite_label(line: dict[str, Any]) -> str:
    """근거 이름에 기간을 넣는다(#660): 'SKT 2024년 영업이익 18,234.1억원'. 공용 evidence_label(검토 결과)은 그대로 둔다."""
    if not line.get("period") or line.get("value") is None:
        return evidence_label(line)
    return evidence_label({**line, "label": f"{line_period(line)} {line['label']}"})


class _Allowed:
    """cite별 허용 숫자. 항목·문장이 인용한 cite로만 숫자를 허용한다."""

    def __init__(self, lines: dict[str, dict[str, Any]], facts: list[dict[str, Any]]):
        self.by_cite = {}
        self.growth: set = set()
        for cite, line in lines.items():
            texts = [_cite_label(line)]
            if line.get("text"):
                texts.append(line["text"])
            if "성장률" in str(line.get("label")) and line.get("value") is not None:
                # 성장률 점(대시보드)은 값 자체가 증감률이라 "3.2% 증가"로 쓸 수 있게 부호를 붙인 형태도 허용한다
                # 기간을 붙여 다른 연도 성장률로 바꿔 쓴 글은 걸리게 한다
                prefix = f"{line_period(line)} " if line.get("period") else ""
                growth = f"{prefix}{'+' if line['value'] >= 0 else ''}{line['value']}{line['unit']}"
                texts.append(growth)
                self.growth |= _nums([growth])
            self.by_cite[cite] = _nums(texts)
        self.facts = [(f, _nums([f["text"]])) for f in facts if f.get("text")]
        # 계산한 증감·증감률(부호가 붙은 숫자). 시점 값과 달리 감소 표현이 숫자와 떨어져 있어도 된다
        self.changes = {n for _, nums in self.facts for n in nums if n[0] is not None and n[3]} | self.growth
        self.published = {cite: line.get("publishedDate") for cite, line in lines.items()}
        self.periods = {cite: line_period(line) for cite, line in lines.items() if line.get("period")}
        # 의견 검사 전에 지울 계정 이름(긴 이름부터 지워 짧은 이름이 긴 이름의 일부만 지우지 않게)
        self.labels = sorted({str(line["label"]) for line in lines.values() if line.get("label")}, key=len, reverse=True)

    def opinion(self, text: str, cites: set[str], *, insight: bool = False) -> re.Match[str] | None:
        """계정 이름을 지운 글에서 찾은 의견 표현. 회사가 제시·발표했다고 밝힌 가이던스 수치 문장의 전망·예상은 보지 않는다
        (숫자 검사가 그 수치를 인용한 문서에서 다시 확인한다). insight면 인사이트 금지 표현을 본다."""
        for label in self.labels:
            text = text.replace(label, " ")
        if insight:
            return insight_ban(text, doc_cited=any(c.startswith(("[doc:", "[news:")) for c in cites))
        return opinion(text, guidance=True, attributed=True)

    def periods_ok(self, text: str, cites: set[str]) -> bool:
        """글에 적은 기간이 인용한 근거의 기간 표기와 맞는지. 같은 해의 근거가 있으면 그 표기 중 하나와 같아야 한다.
        연간 값을 '2025년 4분기'로, 누적 값을 '2025년 3분기'로 쓰면 숫자 검사(분기가 없으면 맞는 것으로 봄)는 통과하므로 따로 본다.
        같은 해의 근거가 없는 기간(문서가 적은 계획 연도 등)은 보지 않는다."""
        cited = [self.periods[c] for c in cites if c in self.periods]
        for m in PERIOD_LABEL_RE.finditer(text):
            if m["sq"]:
                year, label = f"20{m['sy']}", f"20{m['sy']}년 {m['sq']}분기"
            elif m["ye"]:
                year, label = m["y"], f"{m['y']}년 4분기 말"
            else:
                year = m["y"]
                label = f"{year}년" + (f" {m['q']}분기" if m["q"] else "") + (f" {m['kind']}" if m["kind"] else "")
            same_year = [p for p in cited if p.startswith(f"{year}년")]
            if same_year and label not in same_year:
                return False
        return True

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


def _check_sentence(sentence: str, valid_cites: set[str], allowed: _Allowed,
                    *, insight: bool = False) -> tuple[str | None, int, str | None]:
    """(남길 문장 또는 None, 지운 cite 수, 지운 이유). 문장마다 고른 근거의 cite가 있어야 하고, 의견 표현이 없어야 하며,
    숫자·공시일은 그 문장의 cite로 확인한다."""
    raw = CITE_RE.findall(sentence)
    valid = {c for c in raw if c in valid_cites}
    dropped = len(raw) - len([c for c in raw if c in valid_cites])
    cleaned = _tidy(CITE_RE.sub(lambda m: m.group(0) if m.group(0) in valid_cites else "", sentence))
    text = _tidy(CITE_RE.sub(" ", cleaned))
    if not text:
        return None, dropped, None
    opinion = allowed.opinion(text, valid, insight=insight)
    if not valid:
        reason = "유효한 cite 없음"  # 근거 카드에 없는 문장은 요약에 두지 않는다. (메모) 문장도 마찬가지다
    elif opinion:
        reason = f"{'금지' if insight else '의견'} 표현: {opinion.group(0)}"
    else:
        # 계산 사실의 입력 cite를 일부만 단 문장은 빠진 cite를 문장 끝에 채운다
        extra = allowed.missing_inputs(cleaned, valid)
        if extra:
            valid |= set(extra)
            m = re.search(r"[.!?。]$", cleaned)
            cleaned = f"{cleaned[:m.start()] if m else cleaned} {' '.join(extra)}{m.group() if m else ''}"
        reason = ("숫자가 인용한 근거와 다름" if not _passes(cleaned, allowed.for_cites(valid), allowed.changes)
                  else "공시일이 인용한 근거와 다름" if not allowed.dates_ok(cleaned, valid)
                  else "기간 표기가 인용한 근거와 다름" if not allowed.periods_ok(text, valid) else None)
    if reason:
        log.info("요약 %s 문장을 뺐습니다(%s): %s", "인사이트" if insight else "본문", reason, text[:160])
        return None, dropped, f"{text} → {reason}"
    # 숫자가 있는 문장에 문서 쪽 cite를 여럿 달았으면, 빼도 숫자·공시일·기간 검사가 그대로 통과하는 쪽은 그 숫자의 근거가 아니다
    # (예: 정보보호 1조원 문장에 다른 쪽을 함께 단 경우). 독자가 엉뚱한 쪽으로 가지 않게 그 cite를 지운다
    if numbers(_for_check(text)):
        for c in sorted(c for c in valid if c.startswith("[doc:")):
            rest = valid - {c}
            trimmed = _tidy(cleaned.replace(c, ""))
            if any(r.startswith("[doc:") for r in rest) and _passes(trimmed, allowed.for_cites(rest), allowed.changes) and allowed.dates_ok(trimmed, rest) \
                    and allowed.periods_ok(text, rest):
                valid, cleaned, dropped = rest, trimmed, dropped + 1
    return cleaned, dropped, None


def _verify_body(body: str, valid_cites: set[str], allowed: _Allowed) -> tuple[str, int, int, list[str], list[int | None]]:
    """본문을 문단·줄 단위로 확인하고 마크다운 기호 없는 글로 돌려준다(문단 사이는 빈 줄, 문단 안은 한 줄에 사실 하나, #775).
    개조식 한 줄을 문장 하나로 본다. 한 줄에 마침표로 끊긴 문장이 여럿이면 문장마다 따로 보고 줄을 나눈다.
    머리 줄(`## …`)·구분선·표 구분 줄은 버린다. 돌려주는 값: (본문, 지운 cite 수, 지운 문장 수, 지운 문장과 이유,
    초안 문단 번호 → 결과 문단 번호(문단이 모두 지워졌으면 None)). 초안 문단은 글이 있는 문단만 센다.
    목록 기호와 굵게·코드 표시는 지우고 글만 남긴다. 표 행은 칸을 띄어 쓴 한 문장으로 본다."""
    dropped_cites = 0
    blanked = 0
    notes: list[str] = []
    paragraphs: list[tuple[list[str], list[str]]] = [([], [])]  # (초안의 줄, 남은 줄)

    raw_lines = body.splitlines()
    for i, raw_line in enumerate(raw_lines):
        if not raw_line.strip():
            paragraphs.append(([], []))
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
            s, d, note = _check_sentence(sentence, valid_cites, allowed)
            dropped_cites += d
            paragraphs[-1][0].append(sentence)
            if s:
                paragraphs[-1][1].append(s)
            else:
                blanked += 1
                if note:
                    notes.append(note)

    kept: list[str] = []
    index_map: list[int | None] = []
    for drafted, lines in paragraphs:
        if not drafted:
            continue
        index_map.append(len(kept) if lines else None)
        if lines:
            kept.append("\n".join(lines))
    return "\n\n".join(kept), dropped_cites, blanked, notes, index_map


def _verify_insights(items: list[InsightDraft], valid_cites: set[str], allowed: _Allowed, attributed: _Allowed,
                     paragraphs: list[int | None]) -> tuple[list[dict[str, Any]], int, int]:
    """인사이트 항목을 문장 단위로 확인한다. 돌려주는 값: (항목 [{key, text, cites, paragraph?}], 지운 cite 수, 지운 문장 수).
    문장이 모두 지워진 항목은 버리고, 남은 항목은 앞에서 INSIGHT_MAX개만 둔다.
    attributed(의견 문장 숫자까지 허용)는 회사·문서가 밝혔다고 적은 문장에만 쓴다.
    paragraph(#775)는 LLM이 고른 초안 문단 번호를 결과 본문의 문단 번호로 옮긴 값이다. 범위 밖이거나 그 문단이 지워졌으면 칸을 뺀다."""
    out: list[dict[str, Any]] = []
    dropped_cites = blanked = 0
    for item in items:
        kept: list[str] = []
        line = MD_EMPHASIS_RE.sub("", " ".join(item.text.split()))
        lst = MD_LIST_PREFIX_RE.match(line)
        for sentence in _split_sentences(line[lst.end():] if lst else line):
            s, d, _ = _check_sentence(sentence, valid_cites, attributed if ATTRIBUTED_RE.search(sentence) else allowed,
                                      insight=True)
            dropped_cites += d
            if s:
                kept.append(s)
            else:
                blanked += 1
        if kept and len(out) < INSIGHT_MAX:
            text = " ".join(kept)
            entry: dict[str, Any] = {"key": f"in{len(out) + 1}", "text": text, "cites": list(dict.fromkeys(CITE_RE.findall(text)))}
            p = item.paragraph
            if p is not None and 0 <= p < len(paragraphs) and paragraphs[p] is not None:
                entry["paragraph"] = paragraphs[p]
            out.append(entry)
    return out, dropped_cites, blanked


def _title(cited: list[dict[str, Any]]) -> str:
    """인용한 근거 줄의 회사·계정 이름으로 만든 제목(#660: LLM에게 받지 않는다). 회사는 SKT → KT → LGU+ → 그 밖 순서,
    계정은 본문에 나온 순서다. 길면 이름 수를 줄인다(글자를 자르지 않는다)."""
    companies = sorted(dict.fromkeys(ln["company"] for ln in cited if ln.get("company")),
                       key=lambda c: COMPANY_ORDER.get(c, len(COMPANY_ORDER)))
    labels = list(dict.fromkeys(ln["label"] for ln in cited if ln.get("label") and ln.get("value") is not None))
    for n_co, n_label in ((3, 2), (2, 2), (2, 1), (1, 1), (3, 0), (1, 0)):
        names = [p for p in ("·".join(companies[:n_co]), "·".join(labels[:n_label])) if p]
        title = " ".join([*names, TITLE_SUFFIX])
        # 계정 이름에 숫자가 든 경우(주석 번호 등)는 숫자 검사를 거치지 않은 값이라 쓰지 않는다
        if names and len(title) <= TITLE_MAX and not numbers(_for_check(title)):
            return title
    return f"근거 {TITLE_SUFFIX}"


def verify(
    draft: SummaryDraft,
    *,
    lines: dict[str, dict[str, Any]],
    facts: list[dict[str, Any]],
    used_card_ids: list[str],
    expanded_source_card_ids: list[str],
    skipped: list[dict[str, str]],
    warnings: list[str],
    data_version_id: int | None,
    prompt_hash: str,
    charts: list[dict[str, Any]] | None = None,
    dropped_charts: int = 0,
    dropped_sentences: list[str] | None = None,
    card_cites: dict[str, set[str]] | None = None,
    filtered_doc_sentences: int = 0,
    truncated_docs: list[dict[str, Any]] | None = None,
    opinion_lines: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    """초안을 확인하고 계약 7.3 모양(schemaVersion 3)의 결과 dict를 돌려준다. 본문이 모두 지워지면 PipelineError."""
    valid_cites = set(lines)
    allowed = _Allowed(lines, facts)
    body, dropped_cites, blanked, notes, paragraphs = _verify_body(draft.body, valid_cites, allowed)
    if dropped_sentences is not None:
        dropped_sentences.extend(notes)  # 본문이 모두 지워졌을 때 pipeline이 이유를 알려 다시 쓰게 한다
    if not body:
        raise PipelineError(EMPTY_AFTER_VERIFY_MESSAGE)
    # 인사이트의 숫자는 그 cite의 근거 줄 글과 대조한다. 문서가 밝혔다고 적은 문장은 펼칠 때 뺀 의견 문장(원인·전망)의 숫자도 쓸 수 있다
    insight_lines = {c: {**ln, "text": " ".join([ln.get("text") or "", *(opinion_lines or {}).get(c, [])]).strip() or None}
                     for c, ln in lines.items()}
    insights, insight_cites, blanked_insights = _verify_insights(draft.insights, valid_cites, allowed,
                                                                 _Allowed(insight_lines, facts), paragraphs)
    dropped_cites += insight_cites
    if draft.insights and not insights:
        warnings = [*warnings, INSIGHT_EMPTY_WARNING]

    # cite 메타·회사·태그·제목은 LLM이 아니라 코드가 근거 줄에서 채운다
    ordered = [c for c in dict.fromkeys(CITE_RE.findall(body)) if c in lines]
    insight_only = [c for it in insights for c in it["cites"] if c not in ordered]
    cites_out = [
        {
            "cite": c,
            "cardId": lines[c]["cardId"],
            "label": _cite_label(lines[c]),
            "source": lines[c]["source"],
            "publishedDate": lines[c]["publishedDate"],
        }
        for c in dict.fromkeys(ordered + insight_only)  # 인사이트의 cite도 research가 범위·발행일을 재확인한다
    ]
    subject = [lines[c] for c in ordered]  # 제목·회사·태그는 본문 근거로만 만든다

    # 낸 근거가 본문에 하나도 인용되지 않은 카드는 쓰지 못한 카드로 옮긴다(#660). 화면은 skippedCards를 뺀 카드에서만
    # 근거 선을 그으므로, 분량 때문에 빠진 카드가 근거로 쓴 것처럼 이어지지 않는다
    cited = set(ordered) | set(insight_only)
    not_cited = [cid for cid in used_card_ids if (card_cites or {}).get(cid) is not None and not card_cites[cid] & cited]
    if not_cited:
        used_card_ids = [cid for cid in used_card_ids if cid not in not_cited]
        skipped = [*skipped, *({"cardId": cid, "reason": "NOT_CITED"} for cid in not_cited)]
        warnings = [*warnings, NOT_CITED_WARNING.format(n=len(not_cited))]
    companies = sorted({ln["company"] for ln in subject if ln.get("company")})

    # 차트는 본문 아래에 순서대로 그린다. 본문 근거에 없는 회사의 차트는 버린다(SKT 요약에 LGU+ 차트가 붙지 않게)
    charts_out: list[dict[str, Any]] = []
    for chart in charts or []:
        if chart["args"]["company"] in companies:
            charts_out.append({**chart, "key": f"ch{len(charts_out) + 1}"})
        else:
            dropped_charts += 1
    if dropped_charts:
        warnings = [*warnings, CHART_DROPPED_WARNING]

    return {
        "schemaVersion": SCHEMA_VERSION,
        "summary": {
            "title": _title(subject),
            "body": body,
            "cites": cites_out,
            "charts": charts_out,
            "insights": insights,
            "companies": companies,
            "tags": sorted({t for ln in subject for t in ln.get("tags") or []}),
        },
        "meta": {
            "usedCardIds": used_card_ids,
            "expandedSourceCardIds": expanded_source_card_ids,
            "skippedCards": skipped,
            "droppedCites": dropped_cites,
            "blankedSentences": blanked,
            "blankedInsights": blanked_insights,
            "droppedCharts": dropped_charts,
            "dataVersionId": data_version_id,
            "promptHash": prompt_hash,
            "filteredDocSentences": filtered_doc_sentences,
            "truncatedDocs": truncated_docs or [],
            "opinionLines": sum(map(len, (opinion_lines or {}).values())),
            "warnings": list(dict.fromkeys(warnings)),
        },
    }
