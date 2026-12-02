from typing import Annotated

from fastmcp.dependencies import Depends
from pydantic import Field

from agent_mcp.deps import Scope, current_scope, leased_version
from agent_mcp.schemas import FilingTable
from stores.duckdb import xbrl
from stores.duckdb.tables import get_table
from stores.duckdb.version import OpenVersion


def get_filing_table(
    table_id: Annotated[
        str,
        Field(
            description="공시 표 번호 '{접수번호}:{묶음 코드}', 예 20260318000532:D320000. "
            "cite '[tableId#r행c열]'의 앞부분이다."
        ),
    ],
    max_rows: Annotated[
        int | None,
        Field(ge=1, le=500, description="앞에서부터 이만큼만 행을 준다. 비우면 전부."),
    ] = None,
    scope: Scope = Depends(current_scope),
    opened: OpenVersion = Depends(leased_version),
) -> FilingTable:
    """공시 재무제표 표 하나(손익계산서·재무상태표·현금흐름표 등)를 행·열 그대로 본다.
    cite에 나온 표를 펼쳐 주변 행이나 비교 기간 값을 확인할 때 쓴다. 칸의 cite는 '[table_id#r{r}c{c}]'다."""
    table = get_table(
        opened.cursor(),
        table_id,
        as_of=scope.as_of,
        same=xbrl.cached_same_matches(opened),
    )
    return FilingTable.from_table(table, max_rows)
