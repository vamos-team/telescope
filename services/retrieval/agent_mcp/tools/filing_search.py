"""공시 표(재무제표·주석 표) 찾기. 화면 검색(`/internal/v1/filings/search`, `/filings/notes`)과 같은 저장소 함수를 쓴다.
기준 시점은 헤더(scope.as_of)로만 정한다."""

from typing import Annotated, Literal

from fastmcp.dependencies import Depends
from pydantic import Field

from agent_mcp.deps import Scope, current_scope, leased_version, query_embedder
from agent_mcp.schemas import FilingTableHit, FilingTableRowHit, FilingTableSearch, NoteTable, NoteTables
from stores.duckdb import xbrl
from stores.duckdb.search import TableIndex, search_tables
from stores.duckdb.tables import find_note_tables
from stores.duckdb.version import OpenVersion
from stores.embedder import QueryEmbedder

MAX_ROW_HITS = 5  # 표마다 맞은 행을 앞에서부터 이만큼 준다


def search_filing_tables(
    q: Annotated[
        str,
        Field(min_length=1, max_length=200,
              description="찾을 계정·주제 낱말. 회사 이름을 함께 넣으면 그 회사로 좁힌다. 예: 'SKT 기타영업비용', 'KT 리스부채 만기'"),
    ],
    limit: Annotated[int, Field(ge=1, le=20, description="최대 표 수")] = 8,
    scope: Scope = Depends(current_scope),
    opened: OpenVersion = Depends(leased_version),
    embedder: QueryEmbedder = Depends(query_embedder),
) -> FilingTableSearch:
    """공시 재무제표 표와 XBRL 주석 표에서 계정 이름이 낱말과 맞는 행을 찾는다. 기준 시점 이전 공시만 나온다.
    표마다 표 번호(table_id), 회사, 제목, 연결·별도(basis), 기간, 단위와 맞은 행(r, label, why)을 준다.
    표 내용은 get_filing_table로 읽고, 행의 주석 번호는 list_note_tables로 따라간다."""
    index = opened.memo("table_index", lambda: TableIndex(opened.cursor(), xbrl.cached_same_matches(opened)))
    found = search_tables(index, q, as_of=scope.as_of, limit=limit, embedder=embedder)
    return FilingTableSearch(data_version_id=opened.version.id, tables=[
        FilingTableHit(table_id=t["tableId"], company=t["company"], title=t["title"], basis=t.get("basis"),
                       period=t.get("period"), unit=t.get("unit"), score=t["score"],
                       rows=[FilingTableRowHit(r=h["r"], label=h["label"], why=h["why"])
                             for h in t["hits"][:MAX_ROW_HITS]])
        for t in found])


def list_note_tables(
    rcept_no: Annotated[str, Field(pattern=r"^\d{14}$", description="접수번호 14자리. 표 번호의 ':' 앞부분이다")],
    note_no: Annotated[str, Field(pattern=r"^\d{1,3}(-\d{1,3})?$", description="주석 번호. 예 '19', '15-1'")],
    basis: Annotated[Literal["연결", "별도"], Field(description="연결 또는 별도")],
    scope: Scope = Depends(current_scope),
    opened: OpenVersion = Depends(leased_version),
) -> NoteTables:
    """공시 하나에서 주석 번호가 맞는 주석 표를 찾는다. 재무제표 행의 주석 번호(get_filing_table 행의 notes)를 따라가
    근거 표를 열 때 쓴다. source가 'xbrl'이면 get_filing_table, 'doc'이면 get_document_table로 읽는다.
    기준 시점 뒤 공시이거나 없으면 빈 목록이다."""
    key = {v: k for k, v in xbrl.BASIS_KO.items()}[basis]
    found = find_note_tables(opened.cursor(), rcept_no, note_no, key, as_of=scope.as_of,
                             same=xbrl.cached_same_matches(opened))
    return NoteTables(data_version_id=opened.version.id, tables=[
        NoteTable(table_id=t["tableId"], title=t.get("title") or "", note_no=t.get("noteNo"), basis=t["basis"],
                  source=t["source"])
        for t in found])
