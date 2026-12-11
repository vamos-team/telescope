"""네이버 뉴스 실시간 검색 도구(#756, 설계 #735 D1·D6). 판(DuckDB)에 없는 과거 기사를 찾을 때 쓴다.

ingestion-worker 내부 검색(`live-search`, #733)을 대신 부른다. 기준 시점은 도구 인자가 아니라 범위 헤더(X-Scope-As-Of-Date)로
넘기고, 돌아온 기사도 한 번 더 거른다. 저장(고르기)은 하지 않는다. 한 작업의 호출 수 상한(#735 L3)은 부르는 쪽(카드 구성
Agent)이 센다: retrieval은 여러 Pod(HPA)로 돌고 요청마다 상태를 두지 않아 작업별로 셀 수 없다.
"""
from datetime import date
from typing import Annotated, Any, Literal

from fastmcp.dependencies import Depends
from pydantic import Field, StringConstraints

from agent_mcp.deps import Scope, current_scope, ingest_client, optional_version
from agent_mcp.schemas import NewsLiveArticle, NewsLiveSearch
from errors import InvalidQuery
from stores.companies import COMPANIES, Companies, corp_code_of
from stores.duckdb.version import OpenVersion
from stores.ingest import IngestClient

# 네이버에서 받는 기사 수. 목록 밖 언론사·기준 시점 뒤 기사를 빼고 나면 줄어들어 limit보다 넉넉히 받는다(네이버 상한 50)
LIVE_DISPLAY = 50
LIVE_MAX_LIMIT = 20
NEWS_ID_PREFIX = "news:"


def search_news_live(
    corp_code: Annotated[str, Field(description="회사. DART 고유번호(예: 00159023) 또는 이름(SKT, KT, LGU+). 판의 대상 회사도 된다")],
    query: Annotated[
        str,
        # ingestion-worker(LiveSearchRequest)와 같은 규칙: 앞뒤 공백을 지운 뒤 1~100자. 공백만 있으면 여기서 INVALID_QUERY
        StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
        Field(description="네이버 뉴스 검색어. 회사명과 사건 낱말을 함께 넣는다(예: 'SKT 해킹'). 글자 검색이라 같은 사건도 "
                          "낱말이 다르면('해킹 사태', '유심 정보 유출') 결과가 다르다"),
    ],
    sort: Annotated[Literal["sim", "date"], Field(description="sim 관련도순(과거 사건을 찾을 때), date 최신순")] = "sim",
    limit: Annotated[int, Field(ge=1, le=LIVE_MAX_LIMIT, description="최대 기사 수")] = 10,
    scope: Scope = Depends(current_scope),
    ingest: IngestClient = Depends(ingest_client),
    opened: OpenVersion | None = Depends(optional_version),
) -> NewsLiveSearch:
    """네이버 뉴스에서 회사 기사를 그 자리에서 찾는다(판 밖, 저장 안 함). 판의 뉴스(search_news)에 사건 기사가 없거나 부족할 때 쓴다.
    목록 언론사 기사만 나오고, 기준 시점 이후 기사는 나오지 않는다. 판에 아직 들어가지 않은 기사일 수 있다.
    published_date는 네이버 시각의 날짜이며, 고른 뒤 정해지는 발행일과 다를 수 있다. item은 네이버 원본 항목이다.
    네이버 호출이 실패하면 NEWS_LIVE_UNAVAILABLE 오류이고, 판의 뉴스는 그대로 쓸 수 있다. cite는 [news:{article_id}]다."""
    companies = Companies.of(opened.cursor()) if opened is not None else None
    corp = companies.code_of(corp_code) if companies else corp_code_of(corp_code)
    if corp is None:
        raise InvalidQuery(f"알 수 없는 회사입니다: {corp_code}")
    target = companies.target(corp) if companies and corp not in COMPANIES else None
    company = {"shortName": target.short_name, "name": target.name} if target else None
    cards = ingest.live_search(corp, query, sort, scope.as_of, LIVE_DISPLAY, company)
    articles: list[NewsLiveArticle] = []
    seen: set[str] = set()
    for c in cards:
        a = _article(c, scope.as_of)
        if a is None or a.article_id in seen:
            continue
        seen.add(a.article_id)
        articles.append(a)
        if len(articles) >= limit:
            break
    return NewsLiveSearch(articles=articles)


def _article(card: dict[str, Any], as_of: date) -> NewsLiveArticle | None:
    """실시간 검색 카드(ai-contract 2.21)를 도구 응답으로 옮긴다. 기사 ID·발행일이 없거나 기준 시점 뒤면 뺀다(서버 강제를 한 번 더)."""
    raw_id = card.get("id")
    article_id = raw_id.removeprefix(NEWS_ID_PREFIX) if isinstance(raw_id, str) else ""
    title, item = card.get("title"), card.get("item")
    if not article_id or not isinstance(title, str) or not title or not isinstance(item, dict) or not item:
        return None
    try:
        published = date.fromisoformat(str(card.get("date") or ""))
    except ValueError:
        return None
    if published > as_of:
        return None
    return NewsLiveArticle(
        article_id=article_id, title=title, publisher=str(card.get("publisher") or ""),
        published_date=published.isoformat(), url=card.get("url") or None, description=card.get("summary") or None,
        cite=f"[{NEWS_ID_PREFIX}{article_id}]", item=item,
    )
