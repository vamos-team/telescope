from typing import Annotated

from fastmcp.dependencies import Depends
from pydantic import Field

from agent_mcp.deps import Scope, allowed_documents, current_scope, document_store
from agent_mcp.schemas import DocumentHit, DocumentHits
from stores.chroma.documents import DocumentStore


def search_documents(
    query: Annotated[
        str,
        Field(min_length=1, max_length=500, description="찾을 내용. 주장 문장이나 낱말"),
    ],
    top_k: Annotated[int, Field(ge=1, le=50, description="돌려줄 조각 수")] = 8,
    corp_code: Annotated[
        str | None,
        Field(description="이 회사 문서만. DART 고유번호 또는 회사 이름. 비우면 전부"),
    ] = None,
    scope: Scope = Depends(current_scope),
    allowed: tuple[str, ...] = Depends(allowed_documents),
    store: DocumentStore = Depends(document_store),
) -> DocumentHits:
    """허용된 공개 문서(IR 자료·공시 원문 등)에서 질의와 낱말이 많이 겹치는 조각을 찾는다.
    주장의 근거 문장을 찾을 때 쓴다. 기준 시점 뒤에 발행된 문서는 나오지 않고, 결과가 없으면 빈 목록이다.
    조각마다 문서 버전 번호·발행일·쪽과 cite '[doc:{document_version_id}#p{page}]'가 붙는다."""
    hits = store.search(query, allowed, scope.as_of, top_k, corp_code)
    return DocumentHits(
        query=query,
        as_of_date=scope.as_of.isoformat(),
        hits=[DocumentHit(**h) for h in hits],
    )
