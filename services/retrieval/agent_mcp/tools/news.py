import re
from datetime import date
from typing import Annotated

from fastmcp.dependencies import Depends
from pydantic import Field

from agent_mcp.deps import Scope, current_scope, leased_version
from agent_mcp.schemas import NewsArticle, NewsArticleDetail, NewsSearch
from errors import InvalidQuery, NewsNotFound
from stores.companies import corp_code_of
from stores.duckdb import news
from stores.duckdb.version import OpenVersion

ARTICLE_ID = re.compile(r"[0-9a-f]{16}")  # 화면 기사 열기(screen/router.py)와 같은 모양


def search_news(
    corp_code: Annotated[str, Field(description="회사. DART 고유번호(예: 00159023) 또는 이름(SKT, KT, LGU+, SK브로드밴드)")],
    keywords: Annotated[
        list[str], Field(min_length=1, max_length=news.MAX_KEYWORDS, description="찾을 낱말. 하나라도 제목·요약에 있으면 나온다")
    ],
    date_from: Annotated[date | None, Field(description="이 날짜(yyyy-MM-dd) 이후 발행 기사만. 비우면 처음부터")] = None,
    limit: Annotated[int, Field(ge=1, le=news.MAX_LIMIT, description="최대 기사 수")] = 10,
    scope: Scope = Depends(current_scope),
    opened: OpenVersion = Depends(leased_version),
) -> NewsSearch:
    """회사 뉴스 기사를 낱말로 찾는다. 제목·요약 낱말로만 찾고 본문은 찾지 않는다(임베딩 없음).
    맞은 낱말 수가 많은 순, 같으면 최근 순이다. 기준 시점 이후 기사는 나오지 않는다. cite는 [news:{article_id}]다."""
    corp = corp_code_of(corp_code)
    if corp is None:
        raise InvalidQuery(f"알 수 없는 회사입니다: {corp_code}")
    rows = news.search_news(opened.cursor(), corp, keywords, scope.as_of, date_from, limit)
    return NewsSearch(data_version_id=opened.version.id, articles=[NewsArticle.model_validate(r) for r in rows])


def get_news_article(
    article_id: Annotated[str, Field(description="기사 ID(16자리 16진수). 옛 ID(별칭)면 새 ID의 기사를 준다")],
    scope: Scope = Depends(current_scope),
    opened: OpenVersion = Depends(leased_version),
) -> NewsArticleDetail:
    """기사 하나를 연다(화면 기사 열기와 같은 조회, 별칭 포함). 없거나 기준 시점 뒤 기사면 NEWS_NOT_FOUND,
    판에 뉴스가 없으면 NEWS_UNAVAILABLE. 응답 article_id는 새 ID이고 cite는 [news:{article_id}]다."""
    if not ARTICLE_ID.fullmatch(article_id):
        raise NewsNotFound("기사를 찾을 수 없습니다.", articleId=article_id[:64])
    a = news.screen_article(opened.cursor(), article_id, scope.as_of)
    doc = a["doc"]
    aid = doc["id"].removeprefix("news:")
    return NewsArticleDetail(
        data_version_id=opened.version.id, article_id=aid, title=doc["title"], publisher=doc["publisher"],
        published_date=doc["date"], url=doc["url"] or None, description=doc["summary"], body_text=a["bodyText"],
        corp_codes=[c["corpCode"] for c in a["corps"]], cite=f"[news:{aid}]")
