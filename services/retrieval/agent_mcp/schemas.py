"""도구 응답 모델. 필드는 snake_case(docs/ai/api-spec.md 1장)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel

from stores.files.prepared import Prepared

Basis = Literal["consolidated", "separate"]


class Column(BaseModel):
    c: int
    name: str
    period_type: Literal["duration", "instant"]
    start_date: str | None
    end_date: str


class Row(BaseModel):
    r: int
    label: str
    concept: str
    std_concept: str | None
    depth: int
    path: str
    values: list[float | None]


class FilingTable(BaseModel):
    table_id: str
    rcept_no: str
    corp_code: str
    company: str
    rcept_date: str
    report_code: str
    period: str
    title: str
    note_no: str | None = None  # 주석 표의 주석 번호. 재무제표 본표는 None
    basis: Basis
    unit: str
    cols: list[Column]
    rows: list[Row]
    total_rows: int
    truncated: bool
    cite_format: str

    @classmethod
    def from_table(cls, t: dict[str, Any], max_rows: int | None) -> FilingTable:
        rows = t["rows"][:max_rows] if max_rows else t["rows"]
        return cls(
            table_id=t["tableId"],
            rcept_no=t["rceptNo"],
            corp_code=t["corpCode"],
            company=t["company"],
            rcept_date=t["rceptDate"],
            report_code=t["reportCode"],
            period=t["period"],
            title=t["title"],
            note_no=t.get("noteNo"),
            basis="separate" if t["basis"] == "별도" else "consolidated",
            unit=t["unit"],
            cols=[
                Column(
                    c=i,
                    name=name,
                    period_type=p["type"],
                    start_date=p["start"],
                    end_date=p["end"],
                )
                for i, (name, p) in enumerate(zip(t["cols"], t["colPeriods"]))
            ],
            rows=[
                Row(
                    r=r["r"],
                    label=r["label"],
                    concept=r["conceptId"],
                    std_concept=r["stdConceptId"],
                    depth=r["depth"],
                    path=r["path"],
                    values=r["values"],
                )
                for r in rows
            ],
            total_rows=len(t["rows"]),
            truncated=len(rows) < len(t["rows"]),
            cite_format=f"[{t['tableId']}#r{{r}}c{{c}}]",
        )


class Cell(BaseModel):
    quarter: str
    account: str
    value: float | None
    cite: str | None


class Source(BaseModel):
    value: float | None
    concept: str | None
    rcept_no: str | None
    rcept_date: str | None
    cite: str | None


class DerivedInput(Source):
    role: Literal["annual", "ytd_q3", "ytd_q2", "ytd_q1"]  # 이번 누적(4분기는 annual)과 직전 분기 누적


class Derived(BaseModel):
    op: Literal["subtract"]
    inputs: list[DerivedInput]


class GridRow(Cell, Source):
    period_end: str
    period_type: Literal["ytd", "quarter", "instant"]
    derived: Derived | None = None


class FinancialGrid(BaseModel):
    corp_code: str
    company: str
    basis: Basis
    unit: str
    as_of_date: str | None
    data_version_id: int
    quarters: list[str]
    rows: list[GridRow] | list[Cell]

    @classmethod
    def from_grid(
        cls, g: dict[str, Any], data_version_id: int, compact: bool
    ) -> FinancialGrid:
        row = Cell if compact else GridRow
        return cls(
            **{k: v for k, v in g.items() if k != "rows"},
            data_version_id=data_version_id,
            rows=[row.model_validate(r) for r in g["rows"]],
        )


class DocumentHit(BaseModel):
    document_version_id: str
    doc_version: str
    document_key: str | None
    company: str | None
    doc_type: str | None
    period: str | None
    published_date: str
    unit_id: str | None
    page: int | None
    section: str | None
    table_ids: list[str]
    text: str
    score: float
    cite: str


class DocumentRef(BaseModel):
    document_version_id: str
    doc_version: str


class DocumentHits(BaseModel):
    as_of_date: str
    hits: list[DocumentHit]
    missing_documents: list[DocumentRef]


class DocumentHitsBatch(BaseModel):
    as_of_date: str
    results: list[list[DocumentHit]]
    missing_documents: list[DocumentRef]


class DocumentCell(BaseModel):
    r: int
    c: int
    row_label: str | None
    row_path: list[str] | None
    col_path: list[str] | None
    text: str | None
    value: float | None
    value_base: float | None
    unit: str | None
    period: str | None


class DocumentTable(BaseModel):
    table_id: str
    document_version_id: str
    doc_version: str
    document_key: str
    doc_type: str | None
    corp_code: str | None
    rcept_no: str | None
    period: str | None
    published_date: str
    page: int | None
    section_path: list[str]
    title: str | None
    unit: str | None
    origin: Literal["code", "vlm"]
    n_rows: int | None
    n_cols: int | None
    rows: list[list[str | None]]
    row_labels: list[str | None]
    cells: list[DocumentCell]
    total_rows: int
    truncated: bool
    cite: str


class UploadedFigure(BaseModel):
    label: str
    value: float
    unit: str
    period: str
    cite: str


class UploadedDocument(BaseModel):
    document_version_id: str
    published_date: str
    summary: str | None
    figures: list[UploadedFigure]
    tags: list[str]
    cite: str

    @classmethod
    def from_prepared(cls, p: Prepared) -> UploadedDocument:
        doc = f"doc:{p.document_version_id}"
        return cls(
            document_version_id=p.document_version_id,
            published_date=p.published_date.isoformat(),
            summary=p.summary,
            figures=[
                UploadedFigure(**f.model_dump(), cite=f"[{doc}#f{i}]")
                for i, f in enumerate(p.figures)
            ],
            tags=p.tags,
            cite=f"[{doc}]",
        )


class NewsArticle(BaseModel):
    article_id: str
    title: str
    publisher: str
    published_date: str
    url: str | None
    description: str | None
    image_url: str | None
    matched: int
    cite: str


class NewsSearch(BaseModel):
    data_version_id: int
    articles: list[NewsArticle]


class NewsArticleFull(BaseModel):
    article_id: str
    title: str
    publisher: str
    published_date: str
    url: str | None
    description: str | None
    body_text: str | None
    corp_codes: list[str]
    cite: str
    requested_ids: list[str]  # 이 기사로 풀린 요청 ID(옛 ID 포함, 요청 순서). article_id가 요청한 ID와 다를 수 있다
    pending: bool = False


class NewsArticles(BaseModel):
    data_version_id: int
    articles: list[NewsArticleFull]
    missing: list[str]  # 없는 기사·기준 시점 뒤 기사의 요청 ID


class NewsLiveArticle(BaseModel):
    """네이버 뉴스 실시간 검색 기사(판 밖, #756). published_date는 네이버 시각의 KST 날짜이고, 고른 뒤 정해지는 발행일과 다를 수 있다."""
    article_id: str
    title: str
    publisher: str
    published_date: str
    url: str | None
    description: str | None
    cite: str
    item: dict[str, Any]  # 네이버 원본 항목. 고르기(research)에 그대로 넘긴다(#735 D2)


class NewsLiveSearch(BaseModel):
    articles: list[NewsLiveArticle]


class ClosePoint(BaseModel):
    date: str
    close: float


class CurrentPrice(BaseModel):
    value: float
    unit: str
    date: str


class PriceHistory(BaseModel):
    data_version_id: int
    corp_code: str
    current_price: CurrentPrice | None  # 기준 시점 이하 마지막 종가. 없으면 None
    stock: list[ClosePoint]  # 오래된 순
    kospi: list[ClosePoint]
    induty_code: str | None = None  # DART 기업개황 업종코드(market.company). 없으면 None


class DocumentTableHit(BaseModel):
    table_id: str
    document_version_id: str
    doc_type: str
    period: str | None
    published_date: str
    section: str
    title: str
    matched: int
    header: list[str]
    rows: list[list[str]]
    cite: str


class DocumentTableSearch(BaseModel):
    data_version_id: int
    tables: list[DocumentTableHit]


class FilingTableRowHit(BaseModel):
    r: int
    label: str
    why: str


class FilingTableHit(BaseModel):
    table_id: str
    company: str
    title: str
    basis: str | None
    period: str | None
    unit: str | None
    score: float
    rows: list[FilingTableRowHit]


class FilingTableSearch(BaseModel):
    data_version_id: int
    tables: list[FilingTableHit]


class NoteTable(BaseModel):
    table_id: str
    title: str
    note_no: str | None
    basis: str
    source: Literal["xbrl", "doc"]


class NoteTables(BaseModel):
    data_version_id: int
    tables: list[NoteTable]


class DocumentUnitRef(BaseModel):
    unit_id: str
    title: str
    page: int | None


class DocumentUnits(BaseModel):
    document_version_id: str
    units: list[DocumentUnitRef]


class DocumentUnit(BaseModel):
    document_version_id: str
    unit_id: str
    title: str
    page: int | None
    text: str
    table_ids: list[str]
    total_chars: int
    truncated: bool
    next_start_char: int | None
    cite: str


class DocumentUnitMatch(BaseModel):
    unit_id: str
    title: str
    page: int | None
    lines: list[str]
    table_ids: list[str]


class DocumentFind(BaseModel):
    document_version_id: str
    keywords: list[str]
    units: list[DocumentUnitMatch]
    truncated: bool
    cite: str
