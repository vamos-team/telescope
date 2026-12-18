"""① 문장 해석: LLM이 회사·기간·계정·낱말을 뽑고, 코드가 목록과 기준 시점으로 확인한다(설계 6장 ①)."""

from __future__ import annotations

import logging
import re
from datetime import date

from card_plan.llm import LLM, call_json
from card_plan.models import Interpretation, aliases, company_names

log = logging.getLogger(__name__)

_QUARTER = re.compile(r"^(\d{4})Q([1-4])$")
_YEAR = re.compile(r"^(\d{4})$")
_QUARTER_END = {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}
FAIL = "문장을 해석하지 못했습니다."


class NoCompany(Exception):
    """문장에서 고를 수 있는 회사를 찾지 못했다. 작업은 빈 배치안으로 끝난다(설계 6장 ①)."""


class AboutProduct(Exception):
    """자료 요청이 아니라 서비스·Stella·캔버스 자체를 묻는 문장이다. 작업은 정해 둔 답과 빈 배치안으로 끝난다(#1036)."""

    def __init__(self, topic: str) -> None:
        super().__init__(topic)
        self.topic = topic


def period_end(period: str) -> date | None:
    if m := _QUARTER.match(period):
        y, q = int(m[1]), int(m[2])
        return date(y, *_QUARTER_END[q])
    if m := _YEAR.match(period):
        return date(int(m[1]), 12, 31)
    return None


def period_start(period: str) -> date | None:
    end = period_end(period)
    if end is None:
        return None
    return date(end.year, end.month - 2, 1) if "Q" in period else date(end.year, 1, 1)


def latest_quarter(as_of: date) -> str:
    """as_of 이하에서 끝난 가장 늦은 분기."""
    y, q = as_of.year, (as_of.month - 1) // 3 + 1
    if as_of < date(y, *_QUARTER_END[q]):
        y, q = (y, q - 1) if q > 1 else (y - 1, 4)
    return f"{y}Q{q}"


def confirm(raw: Interpretation, as_of: date, accounts: list[str]) -> Interpretation:
    names, alias = company_names(), aliases()
    companies = list(dict.fromkeys(c for c in (alias.get(x.strip(), x.strip()) for x in raw.companies) if c in names))
    dropped = [x for x in raw.companies if alias.get(x.strip(), x.strip()) not in names]
    allowed = set(accounts)
    accs = list(dict.fromkeys(a for a in raw.accounts if a in allowed))
    # 시작한 기간만 남긴다. 진행 중인 기간(예: 기준 시점 9월의 2025년)은 공시된 분기로 후보 찾기가 좁힌다
    periods = list(dict.fromkeys(p for p in raw.periods if (start := period_start(p)) is not None and start <= as_of))
    if dropped or len(accs) < len(raw.accounts) or len(periods) < len(raw.periods):
        log.info("해석에서 버린 값: 회사 %s, 계정 %s, 기간 %s", dropped,
                 [a for a in raw.accounts if a not in allowed], [p for p in raw.periods if p not in periods])
    if not companies:
        raise NoCompany
    out = Interpretation(companies=companies, periods=periods or [latest_quarter(as_of)], accounts=accs,
                         keywords=[k.strip() for k in raw.keywords if k.strip()][:5], query=raw.query.strip(),
                         about=raw.about)
    out._period_defaulted = not periods
    return out


def interpret(llm: LLM, prompt: str, as_of: date, accounts: list[str]) -> Interpretation:
    data = {"prompt": prompt, "as_of_date": as_of.isoformat(), "companies": list(company_names()), "accounts": accounts}
    raw = call_json(llm, "interpret", data, Interpretation, FAIL)
    if raw.about != "none":  # 회사 확인보다 먼저 본다. "캔버스는 SKT가 기획했어?"처럼 회사 이름이 있어도 자료를 찾지 않는다
        raise AboutProduct(raw.about)
    return confirm(raw, as_of, accounts)
