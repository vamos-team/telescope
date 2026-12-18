"""카드 구성 단계 사이에 오가는 모델."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, PrivateAttr

from analysis import companies as request_companies

COMPANIES = ("SKT", "KT", "LGU+", "SKB")
ALIASES = {
    "SK텔레콤": "SKT", "에스케이텔레콤": "SKT",
    "케이티": "KT",
    "LG유플러스": "LGU+", "엘지유플러스": "LGU+", "LGU": "LGU+", "LG U+": "LGU+",
    "SK브로드밴드": "SKB", "에스케이브로드밴드": "SKB",
}


def company_names() -> tuple[str, ...]:
    """문장에서 고를 수 있는 회사: 지금 4곳과 요청의 켜진 새 회사(#917)."""
    return request_companies.names(COMPANIES)


def aliases() -> dict[str, str]:
    """다른 표기 → 회사 이름. 요청의 새 회사는 정식 이름으로도 찾는다(#917)."""
    return {**ALIASES, **{c.name: c.short_name for c in request_companies.extra(enabled_only=True)
                          if c.name and c.name not in ALIASES}}


# retrieval 응답의 회사 이름 → 캔버스 회사 이름. 나머지(SKT, KT, LGU+)는 같다
RETRIEVAL_COMPANY = {"SK브로드밴드": "SKB", "LG유플러스": "LGU+"}


class Interpretation(BaseModel):
    """① 문장 해석 결과. 숫자 칸이 없다(문장 속 숫자는 쓰지 않는다)."""

    model_config = ConfigDict(extra="forbid")

    companies: list[str]
    periods: list[str]   # 분기 2025Q3 또는 연도 2025
    accounts: list[str]  # retrieval grid.ACCOUNTS 키
    keywords: list[str]
    query: str
    # 자료 요청이 아니라 서비스·Stella(`service`)나 캔버스·협업 기능(`canvas`) 자체를 묻는 문장인지(#1036)
    # 기본값을 두지 않는다. 스키마의 필수 칸이어야 LLM이 칸을 빼먹었을 때 조용히 none이 되지 않고 다시 묻는다
    about: Literal["none", "service", "canvas"]
    # 문장에 기간이 없어 기준 시점 분기를 기본으로 넣었는지. LLM 스키마에는 들어가지 않는다
    _period_defaulted: bool = PrivateAttr(default=False)

    @property
    def period_defaulted(self) -> bool:
        return self._period_defaulted


# ---- ② 도구 호출 루프가 내는 배치안(마감 도구 submit_plan의 인자) ----

class PlanCard(BaseModel):
    """LLM이 낸 카드 하나. 필드는 조회 기록과 대조해 확인한다(verify)."""

    model_config = ConfigDict(extra="ignore")

    key: str
    kind: Literal["table", "doc", "dash", "compare", "news"]
    table_id: str | None = None
    rows: list[int] | None = None
    cols: list[int] | None = None
    document_id: str | None = None
    panel: str | None = None
    article_id: str | None = None
    sources: list[str] | None = None
    reason: str | None = None


class PlanLink(BaseModel):
    model_config = ConfigDict(extra="ignore")

    source: str
    target: str


class Plan(BaseModel):
    model_config = ConfigDict(extra="ignore")

    cards: list[PlanCard]
    links: list[PlanLink] = []


# ---- 조회 기록: 이번 작업의 도구 결과에 나온 자료. 배치안의 ID는 여기 있어야 한다 ----

@dataclass(frozen=True)
class SeenTable:
    """get_filing_table로 읽은 공시 표."""

    table_id: str
    company: str | None
    rcept_date: date
    n_rows: int
    n_cols: int


@dataclass(frozen=True)
class SeenArticle:
    """search_news 결과에 나온 기사(#611). 기사 ID·발행일은 retrieval 응답에서 코드가 옮긴다."""

    article_id: str
    company: str
    published_date: date


@dataclass(frozen=True)
class SeenLiveArticle:
    """search_news_live(네이버 실시간 검색) 결과에 나온 기사(#765). 판에 아직 없을 수 있다.
    발행일은 네이버 시각이라 임시 값이고, research가 고르기 응답의 발행일로 기준 시점을 다시 본다(#735 D3).
    `item`(네이버 원본 항목)은 LLM이 아니라 코드가 결과 카드에 싣는다."""

    article_id: str
    company: str
    published_date: date
    item: dict[str, Any] = field(compare=False, hash=False)


@dataclass
class Ledger:
    tables: dict[str, SeenTable] = field(default_factory=dict)
    docs: set[str] = field(default_factory=set)      # 본문·표·낱말 찾기로 내용을 본 문서의 document_id
    panels: set[str] = field(default_factory=set)    # list_dashboard_panels로 받은 패널 ID
    news: dict[str, SeenArticle] = field(default_factory=dict)  # search_news로 받은 기사(기사 ID → 기사)
    live: dict[str, SeenLiveArticle] = field(default_factory=dict)  # search_news_live로 받은 기사(#765)
    live_calls: int = 0                              # 부른 네이버 검색 수(#735 L3 상한을 센다)
    calls: int = 0                                   # 부른 조회 도구 수(마감 도구 빼고)
