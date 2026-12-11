import logging
import re
from datetime import date
from typing import Annotated

from fastmcp.dependencies import Depends
from pydantic import Field, ValidationError

from agent_mcp.deps import Scope, current_scope, ingest_client, leased_version
from agent_mcp.schemas import NewsArticle, NewsArticleFull, NewsArticles, NewsSearch
from errors import InvalidQuery, NewsLiveUnavailable
from stores.companies import Companies
from stores.duckdb import news
from stores.duckdb.version import OpenVersion
from stores.ingest import IngestClient

log = logging.getLogger(__name__)

PICKED_ID = re.compile(r"[0-9a-f]{16}")


def search_news(
    corp_code: Annotated[str, Field(description="회사. DART 고유번호(예: 00159023) 또는 판의 대상 회사 이름(예: SKT, SK브로드밴드)")],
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
    corp = Companies.of(opened.cursor()).code_of(corp_code)  # 판의 대상 회사 표(#917). 표 없는 판은 고정 목록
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
    ingest: IngestClient = Depends(ingest_client),
) -> NewsArticles:
    """기사 ID 여러 개의 제목·발행일·본문·관련 회사를 읽는다. 없는 기사와 기준 시점 이후 기사는 missing에 요청 ID로 나온다.
    옛 ID는 새 ID로 풀어 주고, 같은 기사는 한 번만 나온다. article_id·cite는 새 ID이고,
    요청한 ID는 기사마다 requested_ids에 담긴다. 판에 없는 기사가 사용자가 고른 기사(적재 전)면 pending=true로 함께 나오고,
    근거로 그대로 쓸 수 있다. 이 판에 뉴스가 없으면 NEWS_UNAVAILABLE 오류다. cite는 [news:{article_id}]다."""
    rows, missing = news.articles_by_ids(opened.cursor(), article_ids, scope.as_of)
    articles = [NewsArticleFull.model_validate(r) for r in rows]
    pending = _pending(ingest, missing, scope.as_of)
    found = {i for a in pending for i in a.requested_ids}
    return NewsArticles(data_version_id=opened.version.id, articles=articles + pending,
                        missing=[m for m in missing if m not in found])


def _pending(ingest: IngestClient, missing: list[str], as_of: date) -> list[NewsArticleFull]:
    ids = [m for m in missing if PICKED_ID.fullmatch(m)]
    if not ids:
        return []
    try:
        rows, _ = ingest.lookup_pins(ids, as_of)
    except (NewsLiveUnavailable, InvalidQuery) as e:
        log.warning("고른 기사 이어 찾기를 건너뜀: %s", e.message)
        return []
    asked, out = set(ids), []
    for r in rows:
        try:
            a = NewsArticleFull.model_validate({**r, "pending": True})
            ok = a.article_id in asked and date.fromisoformat(a.published_date) <= as_of
        except (ValidationError, ValueError):
            continue
        if ok:
            out.append(a.model_copy(update={"requested_ids": [a.article_id]}))
            asked.discard(a.article_id)
    return out
