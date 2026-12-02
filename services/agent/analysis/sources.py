"""그래프에 주입하는 자료 함수의 모양.

retrieval 두 경로가 아직 501이고(설계 문서 8장 P1), 표 카드 셀과 DuckDB의 대응(P2)·문서 카드 요약 경로(P7)·
개념 태그 목록 원본(P8)이 정해지지 않았다. 그래서 이 모듈은 함수의 입출력만 정하고, 실제 구현은 선행 조건이
풀린 뒤 붙인다. 시험은 가짜 함수를 넣는다.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from job_shell.jobs.pipeline import JobContext
from pydantic import BaseModel, ConfigDict, Field

DocSourceName = Literal["IR", "AR", "뉴스", "사내 자료"]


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


class DocFigure(BaseModel):
    """문서 카드의 수치 하나."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1)
    value: float = Field(allow_inf_nan=False)
    unit: str = Field(min_length=1)
    period: str | None = Field(default=None, pattern=r"^\d{4}Q[1-4]$")


class DocInfo(BaseModel):
    """문서 카드의 내용. 발행일과 버전 ID는 허용 문서 목록의 값을 쓴다."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1)
    source: DocSourceName
    company: str | None = None
    summary: str | None = None
    figures: list[DocFigure] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class Chunk(BaseModel):
    """문서 검색 결과 조각 하나."""

    model_config = ConfigDict(extra="forbid")

    document_version_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    source: DocSourceName
    company: str | None = None
    text: str = Field(min_length=1)
    published_date: date
    tags: list[str] = Field(default_factory=list)


# (ctx, 데이터 판, 표 카드) → 셀 목록
TableSource = Callable[[JobContext, dict[str, Any], dict[str, Any]], list[TableCell]]
# (ctx, 허용 문서 한 건, 문서 카드) → 문서 내용. 찾지 못하면 None
DocCardSource = Callable[[JobContext, dict[str, Any], dict[str, Any]], DocInfo | None]
# (ctx, 검색어, 허용 문서 버전 ID 목록(1개 이상)) → 조각 목록
SearchSource = Callable[[JobContext, str, list[str]], list[Chunk]]


@dataclass(frozen=True)
class Sources:
    tables: TableSource
    doc_card: DocCardSource
    search: SearchSource
    # 개념 태그 목록 [{"tag": "da", "name": "감가상각비"}, ...]. 원본 위치는 P8에서 정한다
    tags: tuple[dict[str, str], ...]
    companies: tuple[str, ...] = ("SKT", "KT", "LGU+", "SKB")
