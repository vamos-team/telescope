from typing import Annotated

from fastmcp.dependencies import Depends
from pydantic import Field

from agent_mcp.deps import Scope, allowed_document_keys, current_scope, leased_version
from agent_mcp.schemas import DocumentTableHit, DocumentTableSearch
from errors import InvalidQuery
from stores.companies import corp_code_of
from stores.duckdb import doc_tables
from stores.duckdb.version import OpenVersion


def search_document_tables(
    corp_code: Annotated[str, Field(description="회사. DART 고유번호(예: 00159023) 또는 이름(SKT, KT, LGU+, SK브로드밴드)")],
    keywords: Annotated[
        list[str],
        Field(min_length=1, max_length=doc_tables.MAX_SEARCH_KEYWORDS,
              description="찾을 낱말(예: 투자한 회사 이름). 하나라도 표의 행(머리 행 빼고)에 있으면 나온다"),
    ],
    limit: Annotated[int, Field(ge=1, le=doc_tables.MAX_SEARCH_LIMIT, description="최대 표 수")] = 5,
    scope: Scope = Depends(current_scope),
    keys: dict[str, str] = Depends(allowed_document_keys),
    opened: OpenVersion = Depends(leased_version),
) -> DocumentTableSearch:
    """공용 문서(공시 원문·IR 자료)의 원문 표에서 낱말이 든 행을 찾는다. 대소문자를 가리지 않는 글자 일치다(임베딩 없음).
    문서 검색 조각에 없는 표 행(예: 타법인출자 현황의 투자처 이름)을 찾을 때 쓴다. 허용 문서의 기준 시점 이전 표만 나온다.
    드문 낱말이 맞은 표가 앞, 같으면 최근 순이다. 표마다 낱말이 든 행을 3개까지 준다. cite는 '[doc:{document_version_id}]'다."""
    corp = corp_code_of(corp_code)
    if corp is None:
        raise InvalidQuery(f"알 수 없는 회사입니다: {corp_code}")
    rows = doc_tables.search_document_tables(opened.cursor(), corp, keywords, keys, scope.as_of, limit)
    return DocumentTableSearch(data_version_id=opened.version.id,
                               tables=[DocumentTableHit.model_validate(r) for r in rows])
