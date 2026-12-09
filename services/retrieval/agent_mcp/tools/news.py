from datetime import date
from typing import Annotated

from fastmcp.dependencies import Depends
from pydantic import Field

from agent_mcp.deps import Scope, current_scope, leased_version
from agent_mcp.schemas import NewsArticle, NewsArticleFull, NewsArticles, NewsSearch
from errors import InvalidQuery
from stores.companies import corp_code_of
from stores.duckdb import news
from stores.duckdb.version import OpenVersion


def search_news(
    corp_code: Annotated[str, Field(description="회사. DART 고유번호(예: 00159023) 또는 이름(SKT, KT, LGU+, SK브로드밴드)")],
    keywords: Annotated[
        list[str] | None,
        Field(max_length=news.MAX_KEYWORDS, description="찾을 낱말. 하나라도 제목·요약에 있으면 나온다. 비우면 최근 기사"),
    ] = None,
    date_from: Annotated[date | None, Field(description="이 날짜(yyyy-MM-dd) 이후 발행 기사만. 비우면 처음부터")] = None,
    limit: Annotated[int, Field(ge=1, le=news.MAX_LIMIT, description="최대 기사 수")] = 10,
    scope: Scope = Depends(current_scope),
    opened: OpenVersion = Depends(leased_version),
) -> NewsSearch:
    """회사 뉴스 기사를 낱말로 찾는다. 제목·요약 낱말로만 찾고 본문은 찾지 않는다(임베딩 없음).
    맞은 낱말 수가 많은 순, 같으면 최근 순이다. 낱말을 비우면 그 회사의 최근 기사를 최근 순으로 준다. 기준 시점 이후 기사는 나오지 않는다. cite는 [news:{article_id}]다."""
    corp = corp_code_of(corp_code)
    if corp is None:
        raise InvalidQuery(f"알 수 없는 회사입니다: {corp_code}")
    rows = news.search_news(opened.cursor(), corp, keywords or [], scope.as_of, date_from, limit)
    return NewsSearch(data_version_id=opened.version.id, articles=[NewsArticle.model_validate(r) for r in rows])


def get_news_articles(
    article_ids: Annotated[
        list[str], Field(min_length=1, max_length=news.MAX_ARTICLES, description="기사 ID(옛 ID도 됨). search_news의 article_id")
    ],
    scope: Scope = Depends(current_scope),
    opened: OpenVersion = Depends(leased_version),
) -> NewsArticles:
    """기사 ID 여러 개의 제목·발행일·본문·관련 회사를 읽는다. 없는 기사와 기준 시점 이후 기사는 missing에 요청 ID로 나온다.
    옛 ID는 새 ID로 풀어 주고, 같은 기사는 한 번만 나온다. article_id·cite는 새 ID이고,
    요청한 ID는 기사마다 requested_ids에 담긴다. 이 판에 뉴스가 없으면 NEWS_UNAVAILABLE 오류다. cite는 [news:{article_id}]다."""
    rows, missing = news.articles_by_ids(opened.cursor(), article_ids, scope.as_of)
    return NewsArticles(data_version_id=opened.version.id, articles=[NewsArticleFull.model_validate(r) for r in rows],
                        missing=missing)
