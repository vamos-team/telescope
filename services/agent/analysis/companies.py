"""요청의 회사 목록(#917, docs/backend/ai-contract.md 2.14 "회사 목록").

research는 에이전트 요청에 회사 표 전체를 `companies`로 싣는다. 모듈마다 가진 회사 표(고정 4곳과 그 모듈의 규칙, 예:
검토 문서 검색은 SKB로 좁히지 않음)는 그대로 두고, **고정 4곳 밖의 회사만** 요청에서 더한다. 그래서 지금 4곳의 동작은
요청에 목록이 있든 없든 같고, 목록이 없으면(예전 research) 지금과 완전히 같다.

목록은 파이프라인 입구(`scoped`)에서 작업마다 정해 두고 모듈이 읽는다. job-shell은 작업 하나를 한 스레드에서 돌리고,
`asyncio.run`이 만드는 작업에도 값이 이어진다(contextvars).
"""

from __future__ import annotations

import functools
import re
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Callable

# 지금 4곳(고유번호 → 캔버스 회사 이름). 이 회사들은 모듈마다의 예전 규칙을 그대로 쓴다
FIXED: dict[str, str] = {"00159023": "SKT", "00190321": "KT", "00231363": "LGU+", "00243988": "SKB"}
_CORP = re.compile(r"^\d{8}$")
_STOCK = re.compile(r"^\d{6}$")


@dataclass(frozen=True)
class RequestCompany:
    """요청의 회사 한 곳(job-shell이 snake_case로 넘긴다)."""

    corp_code: str
    short_name: str
    name: str
    stock_code: str | None
    industry: str
    industry_name: str
    enabled: bool

    @property
    def listed(self) -> bool:
        """상장사인지(종목코드 있음). 차트·애널리스트 의견처럼 상장사만 쓰는 곳이 고른다."""
        return self.stock_code is not None


_EXTRA: ContextVar[tuple[RequestCompany, ...]] = ContextVar("agent_request_companies", default=())
# 요청 목록의 켜진 회사 업종 이름(목록 순서, 중복 없음). 고정 4곳도 센다. 목록이 없으면 비어 있다(= 통신)
_INDUSTRIES: ContextVar[tuple[str, ...]] = ContextVar("agent_request_industries", default=())
# 프롬프트의 업종 자리(#917 ③). 지금 회사(통신)면 예전 문장 그대로 "통신사"가 된다
INDUSTRY_SLOT = "{{업종 회사}}"
DEFAULT_INDUSTRY = "통신"


def parse(payload: dict[str, Any]) -> tuple[RequestCompany, ...]:
    """payload의 `companies`에서 고정 4곳 밖의 회사를 읽는다. 모양이 틀린 항목·고정 4곳과 이름이 겹치는 항목은 버린다
    (job-shell이 이미 검사하지만, 회사 하나 때문에 작업 전체를 실패시키지 않는다)."""
    out: list[RequestCompany] = []
    seen: set[str] = set(FIXED.values())
    codes: set[str] = set(FIXED)
    for c in payload.get("companies") or []:
        if not isinstance(c, dict):
            continue
        corp, short = str(c.get("corp_code") or ""), str(c.get("short_name") or "").strip()
        stock = c.get("stock_code") or None
        if not _CORP.match(corp) or not short or corp in codes or short in seen:
            continue
        if stock is not None and not _STOCK.match(str(stock)):
            stock = None
        codes.add(corp)
        seen.add(short)
        out.append(RequestCompany(corp, short, str(c.get("name") or short), stock, str(c.get("industry") or ""),
                                  str(c.get("industry_name") or ""), bool(c.get("enabled", True))))
    return tuple(out)


def scoped(fn: Callable[..., Any]) -> Callable[..., Any]:
    """파이프라인 함수 `(ctx, payload)`를 감싸 그 작업 동안 요청의 회사 목록을 정해 둔다."""

    @functools.wraps(fn)
    def run(ctx: Any, payload: dict[str, Any], *args: Any, **kwargs: Any) -> Any:
        token = _EXTRA.set(parse(payload))
        industries = _INDUSTRIES.set(industries_of(payload))
        try:
            return fn(ctx, payload, *args, **kwargs)
        finally:
            _INDUSTRIES.reset(industries)
            _EXTRA.reset(token)

    return run


def extra(*, enabled_only: bool = False, listed_only: bool = False) -> tuple[RequestCompany, ...]:
    """지금 작업의 고정 4곳 밖 회사(요청 순서). 꺼진 회사는 이름 대응에만 쓰므로, 고를 수 있는 목록에는 `enabled_only`."""
    return tuple(c for c in _EXTRA.get()
                 if (not enabled_only or c.enabled) and (not listed_only or (c.listed and c.enabled)))


def names(base: tuple[str, ...] | list[str] | frozenset[str], *, enabled_only: bool = True,
          listed_only: bool = False) -> tuple[str, ...]:
    """모듈의 회사 이름 목록에 요청의 새 회사 이름을 더한다(모듈 목록 순서 뒤에 요청 순서)."""
    return tuple(base) + tuple(c.short_name for c in extra(enabled_only=enabled_only, listed_only=listed_only)
                               if c.short_name not in base)


def codes_by_name(base: dict[str, str]) -> dict[str, str]:
    """모듈의 '회사 이름 → 고유번호'에 요청의 새 회사(꺼진 회사 포함)를 더한다."""
    return {**base, **{c.short_name: c.corp_code for c in extra() if c.short_name not in base}}


def names_by_code(base: dict[str, str]) -> dict[str, str]:
    """모듈의 '고유번호 → 회사 이름'에 요청의 새 회사(꺼진 회사 포함)를 더한다."""
    return {**base, **{c.corp_code: c.short_name for c in extra() if c.corp_code not in base}}


def find(short_name: str) -> RequestCompany | None:
    """요청의 새 회사 하나를 이름으로 찾는다. 고정 4곳이면 None."""
    return next((c for c in extra() if c.short_name == short_name), None)


def industries_of(payload: dict[str, Any]) -> tuple[str, ...]:
    """요청 목록의 켜진 회사 업종 이름(목록 순서, 중복 없음). 고정 4곳도 센다."""
    names = [str(c.get("industry_name") or "").strip() for c in payload.get("companies") or []
             if isinstance(c, dict) and c.get("enabled", True)]
    return tuple(dict.fromkeys(n for n in names if n))


def industry_company() -> str:
    """프롬프트 업종 자리에 넣을 말. 업종이 통신 하나(또는 목록 없음)면 예전 문장 그대로 "통신사", 다른 업종 하나면
    "{업종} 업종 회사", 여럿이면 "{업종·업종} 업종 회사"다."""
    industries = _INDUSTRIES.get() or (DEFAULT_INDUSTRY,)
    if industries == (DEFAULT_INDUSTRY,):
        return f"{DEFAULT_INDUSTRY}사"
    return f"{'·'.join(industries)} 업종 회사"


def fill_industry(text: str) -> str:
    """프롬프트의 업종 자리를 지금 작업의 업종으로 채운다."""
    return text.replace(INDUSTRY_SLOT, industry_company())

