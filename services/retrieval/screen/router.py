"""화면용 조회 입구(backend research가 부른다). 응답 필드는 docs/frontend/api-spec.md 4.1 · 4.2 · 4.4를 따른다.

어느 DuckDB 판을 읽을지는 research가 요청마다 dataVersion으로 알려 준다(조회 순간의 활성 판).
판이 없거나 틀리면 거절하고 다른 판으로 대신 읽지 않는다. 요청 본문이라 POST를 쓴다.
"""
from __future__ import annotations

import re
from contextlib import AbstractContextManager
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from pydantic.alias_generators import to_camel

from agent_mcp.schemas import DocumentHits
from auth import verify_internal_api_key
from errors import InvalidQuery, NewsNotFound
from stores.companies import Companies
from stores.duckdb import news, xbrl
from stores.duckdb.doc_tables import get_screen_table
from stores.duckdb.metrics import metric_keys, query_metrics
from stores.duckdb.search import TableIndex, search_tables
from stores.duckdb.tables import find_note_tables, get_table
from stores.duckdb.version import DataVersion, OpenVersion
from viz.presets import cached_preset
from viz.spec import Basis, Company, Period, PresetKind, Unit

router = APIRouter(prefix="/internal/v1", dependencies=[Depends(verify_internal_api_key)])
# 적재가 만드는 기사 ID·별칭은 sha256 앞 16자다(ingestion-worker parsers/news.py). 모양이 다르면 찾지 않는다
ARTICLE_ID = re.compile(r"[0-9a-f]{16}")


class ScopedRequest(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")

    data_version: DataVersion
    # 선택: 주면 이 날짜 이후에 공시된 자료는 내주지 않는다(분석 화면 등). 화면 조회는 보통 비운다.
    as_of_date: date | None = None


class TableRequest(ScopedRequest):
    pass


def lease_version(request: Request, version: DataVersion) -> AbstractContextManager[OpenVersion]:
    """조회 동안 판을 빌린다. 빌린 판은 상한 정리로 닫히지 않는다."""
    return request.state.versions.lease(version)



@router.post("/filings/tables/{table_id}")
def filing_table(table_id: str, body: TableRequest, request: Request) -> dict[str, Any]:
    with lease_version(request, body.data_version) as opened:
        table = get_table(opened.cursor(), table_id, as_of=body.as_of_date, same=xbrl.cached_same_matches(opened))
    return {**table, "dataset": {**table["dataset"], "dataVersionId": opened.version.id}}


class NoteTablesRequest(ScopedRequest):
    rcept_no: str = Field(pattern=r"^\d{14}$")
    note_no: str = Field(pattern=r"^\d{1,3}(-\d{1,3})?$")     # 표 응답의 noteNo('12', '15-1')
    basis: Literal["연결", "별도"]                               # 표 응답의 basis. 한 공시에 연결·별도 주석이 같은 번호로 있다


@router.post("/filings/notes")
def filing_note_tables(body: NoteTablesRequest, request: Request) -> dict[str, Any]:
    """행의 주석 번호로 주석 표 찾기. 한 번호에 표가 둘일 수 있어 목록, 없으면 빈 목록."""
    basis = {v: k for k, v in xbrl.BASIS_KO.items()}[body.basis]
    with lease_version(request, body.data_version) as opened:
        data = find_note_tables(opened.cursor(), body.rcept_no, body.note_no, basis, as_of=body.as_of_date,
                                same=xbrl.cached_same_matches(opened))
    return {"data": data, "dataset": {"dataVersionId": opened.version.id}}


class DocumentTableRequest(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")

    data_version: DataVersion
    table_id: str = Field(max_length=300)


@router.post("/documents/table")
def document_table(body: DocumentTableRequest, request: Request) -> dict[str, Any]:
    """공시 원문·IR 자료 안의 표 하나를 글자 그대로 준다."""
    with lease_version(request, body.data_version) as opened:
        table = get_screen_table(opened.cursor(), body.table_id)
    return {**table, "dataset": {"dataVersionId": opened.version.id}}


class UnitsRequest(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")

    doc_version: str = Field(pattern=r"^[^|]+@[^|@]+$", max_length=255)     # 문서 내용 버전 '문서 키@지문'


class UnitRequest(UnitsRequest):
    unit_id: str = Field(pattern=r"^[sp]\d{1,6}$")


@router.post("/documents/units")
def document_units(body: UnitsRequest, request: Request) -> dict[str, Any]:
    """공용 문서의 원문 단위 목록. 공시는 절, IR은 쪽 하나가 한 단위다."""
    return {"data": request.state.documents.units(body.doc_version)}


@router.post("/documents/unit")
def document_unit(body: UnitRequest, request: Request) -> dict[str, Any]:
    """원문 단위 하나의 본문."""
    return request.state.documents.unit(body.doc_version, body.unit_id)


class SearchDocument(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")

    document_version_id: str = Field(pattern=r"^[A-Za-z0-9._:-]{1,128}$")
    doc_version: str = Field(pattern=r"^[A-Za-z0-9._:-]{1,200}@[A-Za-z0-9]{1,64}$")


class DocumentSearchRequest(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")

    data_version: DataVersion
    as_of_date: date
    embed: str = Field(pattern=r"^[A-Za-z0-9._/:-]{1,200}@[A-Za-z0-9]{1,64}$")
    q: str = Field(min_length=1, max_length=200)
    limit: int = Field(default=8, ge=1, le=50)
    corp_code: str | None = Field(default=None, min_length=1, max_length=50)
    documents: list[SearchDocument] = Field(max_length=20000)


@router.post("/documents/search")
def document_search(body: DocumentSearchRequest, request: Request) -> dict[str, Any]:
    keys: dict[str, str] = {}
    for d in body.documents:
        if keys.setdefault(d.document_version_id, d.doc_version) != d.doc_version:
            raise InvalidQuery("같은 문서 버전 번호에 문서 내용 버전이 둘입니다.", documentVersionId=d.document_version_id)
    found: dict[str, Any] = {"hits": [], "missing_documents": []}
    if keys:
        vector = request.state.embedder.encode(body.embed, body.q)
        found = request.state.documents.search(vector, keys, body.embed, body.as_of_date, body.limit, body.corp_code)
    hits = DocumentHits(as_of_date=body.as_of_date.isoformat(), **found)
    return {**_camel(hits.model_dump()), "dataset": {"dataVersionId": body.data_version.id}}


# 회사 짧은 이름. 형식만 보고, 받는 회사는 판을 연 뒤 그 판의 대상 회사 표로 정한다(#912)
ScreenCompany = Annotated[str, StringConstraints(min_length=1, max_length=20)]
PublisherGroup = Literal["daily", "broadcast", "cable", "wire", "economy", "it"]


class NewsSearchRequest(ScopedRequest):
    q: str | None = Field(default=None, max_length=200)
    company: list[ScreenCompany] | None = Field(default=None, max_length=50)
    date_from: date | None = Field(default=None, alias="from")     # 발행일(KST) 범위
    date_to: date | None = Field(default=None, alias="to")
    publisher_groups: list[PublisherGroup] | None = Field(default=None, max_length=6)
    limit: int = Field(default=30, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=10000)


@router.post("/news/search")
def news_search(body: NewsSearchRequest, request: Request) -> dict[str, Any]:
    """화면 뉴스 검색(#611, docs/ai/api-spec.md 3.9). 판에 뉴스가 없으면 NEWS_UNAVAILABLE."""
    with lease_version(request, body.data_version) as opened:
        _require_known(body.company or [], Companies.of(opened.cursor()).screen_names(), "company")
        data, total = news.screen_search(
            opened.cursor(), q=body.q, companies=body.company, date_from=body.date_from, date_to=body.date_to,
            publisher_groups=body.publisher_groups, as_of=body.as_of_date, limit=body.limit, offset=body.offset)
    return {"data": data, "total": total, "dataset": {"dataVersionId": opened.version.id}}


@router.post("/news/articles/{article_id}")
def news_article(article_id: str, body: ScopedRequest, request: Request) -> dict[str, Any]:
    """기사 하나의 원문 필드 전체. 별칭으로 찾으면 응답 ID는 새 ID다. 없거나 기준 시점 뒤면 NEWS_NOT_FOUND."""
    if not ARTICLE_ID.fullmatch(article_id):
        raise NewsNotFound("기사를 찾을 수 없습니다.", articleId=article_id[:64])
    with lease_version(request, body.data_version) as opened:
        article = news.screen_article(opened.cursor(), article_id, body.as_of_date)
    return {**article, "dataset": {"dataVersionId": opened.version.id}}


@router.get("/financials/metrics/keys")
def financial_metric_keys() -> dict[str, Any]:
    return {"keys": metric_keys()}


class MetricsRequest(ScopedRequest):
    companies: list[str] | None = None      # 회사 이름(SKT, KT, LGU+, SK브로드밴드) 또는 DART 고유번호. 없으면 4사
    metrics: list[str] | None = None        # 지표 ID(api-spec 4.4 표). 없으면 전부
    period_from: str | None = Field(default=None, alias="from")   # 연간 2021, 분기 2025Q1
    period_to: str | None = Field(default=None, alias="to")


@router.post("/financials/metrics")
def financial_metrics(body: MetricsRequest, request: Request) -> dict[str, Any]:
    with lease_version(request, body.data_version) as opened:
        result = query_metrics(opened.cursor(), companies=body.companies, metrics=body.metrics,
                               period_from=body.period_from, period_to=body.period_to, as_of=body.as_of_date,
                               same=xbrl.cached_same_matches(opened))
    return {**result, "dataset": {**result["dataset"], "dataVersionId": opened.version.id}}


class SearchRequest(ScopedRequest):
    q: str = Field(min_length=1, max_length=200)     # 검색어 또는 질문 문장
    limit: int = Field(default=20, ge=1, le=100)


@router.post("/filings/search")
def filing_search(body: SearchRequest, request: Request) -> dict[str, Any]:
    with lease_version(request, body.data_version) as opened:
        index = opened.memo("table_index", lambda: TableIndex(opened.cursor(), xbrl.cached_same_matches(opened)))
        data = search_tables(index, body.q, as_of=body.as_of_date, limit=body.limit, embedder=request.state.embedder)
    return {"data": data, "dataset": {"dataVersionId": opened.version.id}}


class ChartRequest(ScopedRequest):
    kind: PresetKind
    company: Company | None = None              # peer_opm 말고는 필수
    period: Period = "y"
    basis: Basis = "consolidated"
    unit: Unit = "eok"


@router.post("/viz/chart")
def viz_chart(body: ChartRequest, request: Request) -> dict[str, Any]:
    """회사 재무 차트 스펙(ChartSpec v1, docs/ai/visualization.md). agent MCP build_chart와 같은 계산이다."""
    with lease_version(request, body.data_version) as opened:
        if body.company is not None:
            _require_known([body.company], Companies.of(opened.cursor()).listed_names(), "company", single=True)
        spec = cached_preset(opened, body.kind, body.company, body.period, body.basis, body.unit,
                             as_of=body.as_of_date)
    # 다른 화면 응답처럼 판 번호는 dataset.dataVersionId에 둔다
    body = _camel(spec.model_dump(exclude={"data_version_id"}))
    return {**body, "dataset": {"dataVersionId": spec.data_version_id}}


def _require_known(values: list[str], allowed: list[str], field: str, *, single: bool = False) -> None:
    """판의 회사 목록에 없는 회사면 예전 Literal 검증과 같은 422 요청 검증 오류를 낸다(#912).

    회사 목록이 판마다 달라 요청 모델에서 못 막고 판을 연 뒤 본다. 응답 모양(`{detail: [...]}`)을 예전과 같게 두어
    부르는 쪽(research)의 오류 처리가 바뀌지 않게 한다."""
    expected = " or ".join([", ".join(repr(a) for a in allowed[:-1]), repr(allowed[-1])]) if len(allowed) > 1 \
        else (repr(allowed[0]) if allowed else "''")
    errors = [{"type": "literal_error", "loc": ("body", field) if single else ("body", field, i),
               "msg": f"Input should be {expected}", "input": v, "ctx": {"expected": expected}}
              for i, v in enumerate(values) if v not in allowed]
    if errors:
        raise RequestValidationError(errors)


def _camel(x: Any) -> Any:
    if isinstance(x, dict):
        return {to_camel(k): _camel(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_camel(v) for v in x]
    return x
