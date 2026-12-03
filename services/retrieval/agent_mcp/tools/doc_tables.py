from typing import Annotated

from fastmcp.dependencies import Depends
from pydantic import Field

from agent_mcp.deps import Scope, allowed_document_keys, current_scope, leased_version
from agent_mcp.schemas import DocumentTable
from stores.duckdb.doc_tables import get_document_table as read_table
from stores.duckdb.version import OpenVersion


def get_document_table(
    table_id: Annotated[
        str,
        Field(
            description="원문 표 번호 '{문서 키}#t{번호}' 또는 '{문서 키}#v{블록}-{번호}'. "
            "search_documents 결과의 table_ids에 나온다."
        ),
    ],
    max_rows: Annotated[
        int | None,
        Field(ge=1, le=500, description="앞에서부터 이만큼만 행을 준다. 비우면 전부."),
    ] = None,
    scope: Scope = Depends(current_scope),
    keys: dict[str, str] = Depends(allowed_document_keys),
    opened: OpenVersion = Depends(leased_version),
) -> DocumentTable:
    """공용 문서(공시 원문·IR 자료) 안의 표 하나를 글자 그대로 본다. 문서 검색 조각에 걸린 표를 펼칠 때 쓴다.
    칸마다 행·열 경로와 숫자 값(value), 단위가 붙는다. cite는 '[doc:{document_version_id}]'다.
    재무제표 숫자는 get_filing_table·query_financials를 쓴다."""
    return DocumentTable.model_validate(
        read_table(opened.cursor(), table_id, keys, scope.as_of, max_rows)
    )
