from typing import Annotated

from fastmcp.dependencies import Depends
from pydantic import Field

from agent_mcp.deps import (
    Scope,
    allowed_document_keys,
    current_embed,
    current_scope,
    document_store,
)
from agent_mcp.schemas import DocumentHits, DocumentHitsBatch
from stores.chroma.documents import DocumentStore

Period = Annotated[
    str | None,
    Field(
        pattern=r"^(\d{4}(Q[1-4])?|Q[1-4])$",
        description="이 기간 문서만. '2025Q3', 연도 '2025'(그 해의 가장 최근 분기), 분기 'Q3'(가장 최근의 3분기). 비우면 전부",
    ),
]


def search_documents(
    query_embedding: Annotated[
        list[float],
        Field(
            min_length=1,
            description="질의 문장 벡터. 작업의 임베딩 모델(X-Scope-Embed)로 만든다",
        ),
    ],
    top_k: Annotated[int, Field(ge=1, le=50, description="돌려줄 조각 수")] = 8,
    corp_code: Annotated[
        str | None,
        Field(description="이 회사 문서만. DART 고유번호 또는 회사 이름. 비우면 전부"),
    ] = None,
    period: Period = None,
    scope: Scope = Depends(current_scope),
    keys: dict[str, str] = Depends(allowed_document_keys),
    embed: str = Depends(current_embed),
    store: DocumentStore = Depends(document_store),
) -> DocumentHits:
    """허용된 공용 문서(IR 자료·공시 원문)에서 질의 벡터와 가까운 조각을 찾는다.
    주장의 근거 문장을 찾을 때 agent 코드가 질의를 임베딩해 부른다. 허용된 문서 내용 버전 안에서만 찾고,
    결과가 없으면 빈 목록이다. 조각마다 문서 버전 번호·발행일·쪽과 cite '[doc:{document_version_id}]'가 붙고,
    조각 안 원문 표는 table_ids를 get_document_table로 연다.
    허용됐지만 저장소에 없는 문서는 missing_documents에 따로 나온다."""
    found = store.search(query_embedding, keys, embed, scope.as_of, top_k, corp_code, period)
    return DocumentHits(as_of_date=scope.as_of.isoformat(), **found)


def search_documents_batch(
    query_embeddings: Annotated[
        list[Annotated[list[float], Field(min_length=1)]],
        Field(min_length=1, max_length=32, description="질의 문장 벡터 목록. 작업의 임베딩 모델(X-Scope-Embed)로 만든다"),
    ],
    top_k: Annotated[int, Field(ge=1, le=50, description="질의마다 돌려줄 조각 수")] = 8,
    corp_code: Annotated[
        str | None,
        Field(description="이 회사 문서만. DART 고유번호 또는 회사 이름. 비우면 전부"),
    ] = None,
    period: Period = None,
    scope: Scope = Depends(current_scope),
    keys: dict[str, str] = Depends(allowed_document_keys),
    embed: str = Depends(current_embed),
    store: DocumentStore = Depends(document_store),
) -> DocumentHitsBatch:
    """search_documents를 질의 여러 개에 대해 한 번에 한다. 범위와 조각 모양은 같고, results는 질의 순서다."""
    found = store.search_many(query_embeddings, keys, embed, scope.as_of, top_k, corp_code, period)
    return DocumentHitsBatch(as_of_date=scope.as_of.isoformat(), **found)
