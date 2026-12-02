from typing import Annotated

from fastmcp.dependencies import Depends
from pydantic import Field

from agent_mcp.deps import Scope, allowed_documents, current_scope, prepared_store
from agent_mcp.schemas import UploadedDocument
from errors import DocumentNotAllowed
from stores.files.prepared import PreparedStore


def read_uploaded_document(
    document_version_id: Annotated[
        str, Field(description="허용 문서 목록에 있는 올린 자료의 문서 버전 번호")
    ],
    scope: Scope = Depends(current_scope),
    allowed: tuple[str, ...] = Depends(allowed_documents),
    store: PreparedStore = Depends(prepared_store),
) -> UploadedDocument:
    """사용자가 올린 사내 자료(예산서·근거 자료)의 준비 결과(요약·숫자·태그)를 읽는다.
    올린 자료는 문서 검색에 들어가지 않으므로 이 도구로 읽는다. 숫자마다 cite '[doc:{id}#f{번호}]'가 붙는다."""
    if document_version_id not in allowed:
        raise DocumentNotAllowed(
            "허용 문서 목록에 없는 문서입니다.", document_version_id=document_version_id
        )
    if document_version_id in scope.allowed_document_keys:
        raise DocumentNotAllowed(
            "공용 문서입니다. search_documents·get_document_table로 읽습니다.",
            document_version_id=document_version_id,
        )
    prepared = store.read(document_version_id)
    if prepared.published_date > scope.as_of:
        raise DocumentNotAllowed(
            "기준 시점 뒤에 발행된 문서입니다.", document_version_id=document_version_id
        )
    return UploadedDocument.from_prepared(prepared)
