"""카드 구성 단계 사이에 오가는 모델."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, PrivateAttr

COMPANIES = ("SKT", "KT", "LGU+", "SKB")
ALIASES = {
    "SK텔레콤": "SKT", "에스케이텔레콤": "SKT",
    "케이티": "KT",
    "LG유플러스": "LGU+", "엘지유플러스": "LGU+", "LGU": "LGU+", "LG U+": "LGU+",
    "SK브로드밴드": "SKB", "에스케이브로드밴드": "SKB",
}


class Interpretation(BaseModel):
    """① 문장 해석 결과. 숫자 칸이 없다(문장 속 숫자는 쓰지 않는다)."""

    model_config = ConfigDict(extra="forbid")

    companies: list[str]
    periods: list[str]   # 분기 2025Q3 또는 연도 2025
    accounts: list[str]  # retrieval grid.ACCOUNTS 키
    keywords: list[str]
    query: str
    # 문장에 기간이 없어 기준 시점 분기를 기본으로 넣었는지. LLM 스키마에는 들어가지 않는다
    _period_defaulted: bool = PrivateAttr(default=False)

    @property
    def period_defaulted(self) -> bool:
        return self._period_defaulted


@dataclass(frozen=True)
class Candidate:
    """② 후보 하나. fields는 결과 카드에 그대로 들어갈 필드다(코드가 만든다)."""

    id: str
    kind: Literal["table", "dash", "doc", "news"]
    fields: dict[str, Any]
    title: str
    snippet: str
    published_date: date
    company: str | None = None
    period: str | None = None  # 표만
    extra: dict[str, Any] = field(default_factory=dict, compare=False)


class Pick(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    reason: str


class Picks(BaseModel):
    model_config = ConfigDict(extra="forbid")

    picks: list[Pick]
