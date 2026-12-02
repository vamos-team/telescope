from typing import Annotated

from fastmcp.dependencies import Depends
from pydantic import Field

from agent_mcp.deps import allowed_documents
from agent_mcp.schemas import UploadedDocument
from errors import DocumentNotAllowed, UploadNotReady


def read_uploaded_document(
    document_version_id: Annotated[
        str, Field(description="허용 문서 목록에 있는 올린 자료의 문서 버전 번호")
    ],
    allowed: tuple[str, ...] = Depends(allowed_documents),
) -> UploadedDocument:
    """사용자가 올린 사내 자료(예산서·근거 자료)의 준비 결과(요약·본문 조각)를 읽는다.
    올린 자료는 문서 검색에 들어가지 않으므로 이 도구로 읽는다."""
    if document_version_id not in allowed:
        raise DocumentNotAllowed(
            "허용 문서 목록에 없는 문서입니다.", document_version_id=document_version_id
        )
    raise UploadNotReady("올린 자료의 준비 결과를 읽는 경로가 아직 없습니다(#134).")
