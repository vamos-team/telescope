"""그래프에 주입하는 자료 함수의 모양.

실제 함수는 `analysis/retrieval.py`에 있다(공시 표 조회, 올린 자료 읽기, 공용 문서 조각 검색). 시험은 가짜 함수를 넣는다.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from job_shell.jobs.pipeline import JobContext
from pydantic import BaseModel, ConfigDict, Field

DocSourceName = Literal["IR", "AR", "뉴스", "사내 자료"]


class CardSkipped(Exception):
    """자료 함수가 카드를 펼칠 수 없을 때 던진다. 그래프는 이 카드를 meta.skippedCards에 사유와 함께 넣는다."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class SearchDeadlineExceeded(TimeoutError):
    """재검색이 남은 시간 예산을 넘겨 멈췄을 때 던진다. partial은 묶음 검색에서 끝낸 요청의 결과(못 끝낸 것은 None)."""

    def __init__(self, partial: list | None = None):
        super().__init__()
        self.partial = partial


class TableCell(BaseModel):
    """표 카드의 셀 하나. 값은 표 단위 그대로이고, 십억원 변환은 그래프 코드가 한다(K7)."""

    model_config = ConfigDict(extra="forbid")

    row: int = Field(ge=0)
    col: int = Field(ge=0)
    label: str = Field(min_length=1)
    tag: str | None = None
    company: str = Field(min_length=1)
    period: str = Field(pattern=r"^\d{4}Q[1-4]$")
    value: float | None = Field(default=None, allow_inf_nan=False)
    unit: str = Field(min_length=1)
    basis: Literal["연결", "별도"] | None = None
    published_date: date
    # 기간 열의 길이(개월). 3이면 그 분기 3개월, 6·9·12면 연초부터 누적, None이면 시점 값(재무상태표).
    # 길이가 다른 열끼리는 증감을 계산하지 않는다
    months: int | None = Field(default=None, ge=1, le=12)


class DocFigure(BaseModel):
    """문서 카드의 수치 하나."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1)
    value: float = Field(allow_inf_nan=False)
    unit: str = Field(min_length=1)
    # 분기('2026Q1') 또는 연도('2026'). 올린 자료의 준비 결과는 연도로 온다
    period: str | None = Field(default=None, pattern=r"^\d{4}(Q[1-4])?$")
    # cite 번호(`[doc:{id}#f{번호}]`). 원본 목록에서 수치를 뺐을 때도 번호가 원본과 같게 남긴다. 없으면 목록 순서
    index: int | None = Field(default=None, ge=0)


class DocInfo(BaseModel):
    """문서 카드의 내용. 발행일과 버전 ID는 허용 문서 목록의 값을 쓴다."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1)
    source: DocSourceName
    company: str | None = None
    summary: str | None = None
    figures: list[DocFigure] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    # 값이 없거나 형식(기간 등)이 맞지 않아 뺀 수치 개수. expand가 경고로 남긴다
    skipped_figures: int = Field(default=0, ge=0)


class Chunk(BaseModel):
    """문서 검색 결과 조각 하나."""

    model_config = ConfigDict(extra="forbid")

    document_version_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    # 공시 원문·잠정실적 조각은 "공시"다. 충분 판정의 공시 숫자는 표 셀만 센다(judge.sufficient)
    source: Literal["공시", "IR", "AR", "뉴스", "사내 자료"]
    company: str | None = None
    text: str = Field(min_length=1)
    published_date: date
    tags: list[str] = Field(default_factory=list)


# (ctx, 데이터 판, 표 카드) → 셀 목록. 표를 찾지 못하면 CardSkipped
TableSource = Callable[[JobContext, dict[str, Any], dict[str, Any]], list[TableCell]]
# (ctx, 허용 문서 한 건, 문서 카드) → 문서 내용. 찾지 못하면 None, 사유가 있으면 CardSkipped
DocCardSource = Callable[[JobContext, dict[str, Any], dict[str, Any]], DocInfo | None]
# (ctx, 검색어, 주장 회사, 문서 버전 ID 목록[, timeout=...]) → 조각 목록.
# 목록이 None이면 허용된 공용 문서 전체, 있으면 그 문서들로 좁힌다. timeout은 재검색 시 남은 시간 예산(초)이다
SearchSource = Callable[..., list[Chunk]]
# (ctx, build_chart 인자 {kind, company, period, basis, unit}) → ChartSpec v1(snake_case, docs/ai/visualization.md 3장).
# 그릴 수 없는 패널이면 CardSkipped
ChartSource = Callable[[JobContext, dict[str, str]], dict[str, Any]]


# (ctx, [(검색어, 회사, versions)], timeout=) → 요청 순서의 조각 목록. 결과는 SearchSource를 하나씩 부른 것과 같다
SearchManySource = Callable[..., list[list[Chunk]]]


@dataclass(frozen=True)
class Sources:
    tables: TableSource
    doc_card: DocCardSource
    search: SearchSource
    # 개념 태그 목록 [{"tag": "dep", "name": "감가상각비"}, ...]. 계정은 retrieval METRICS ID(D29), 주제 태그는 P8
    tags: tuple[dict[str, str], ...]
    companies: tuple[str, ...] = ("SKT", "KT", "LGU+", "SKB")
    # 대시보드 카드 자료 함수. 없으면 대시보드 카드를 DASH_NOT_SUPPORTED로 건너뛴다
    charts: ChartSource | None = None
    search_many: SearchManySource | None = None
