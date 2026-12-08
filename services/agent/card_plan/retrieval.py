"""retrieval MCP 도구를 카드 구성 자료 함수로 잇는다. 범위는 ctx의 연결 헤더로만 간다(analysis/retrieval.py)."""

from __future__ import annotations

import logging
from typing import Any

from job_shell.jobs.pipeline import JobContext, PipelineError

from analysis.retrieval import RetrievalClient, RetrievalError, chart_source, document_search
from card_plan.gather import CardPlanSources, SearchUnavailable
from prediction.embed import QueryEmbedder

log = logging.getLogger(__name__)
FAILED = "자료를 조회하지 못했습니다. 잠시 뒤 다시 시도하세요."


def _tool(client: RetrievalClient, name: str):
    def call(ctx: JobContext, args: dict[str, Any]) -> dict[str, Any]:
        try:
            return client.call(ctx, name, args)
        except RetrievalError as e:
            raise PipelineError(FAILED) from e

    return call


def _optional_tool(client: RetrievalClient, name: str, empty: dict[str, Any]):
    """뉴스·원문 표 검색은 조회가 안 되면(예전 판에 스키마가 없음, 시간 초과) 작업을 실패시키지 않고 unavailable로 알린다.
    gather가 경고를 남긴다."""

    def call(ctx: JobContext, args: dict[str, Any]) -> dict[str, Any]:
        try:
            return client.call(ctx, name, args)
        except Exception:
            log.warning("%s 조회 실패(작업 %s)", name, ctx.job_id, exc_info=True)
            return {**empty, "unavailable": True}

    return call


def _optional_search(search):
    """문서 검색(임베딩·Chroma)이 실패해도 작업을 실패시키지 않는다. gather가 경고를 남기고 다른 후보로 고른다."""

    def call(ctx: JobContext, query: str, company: str | None, versions: list[str] | None):
        try:
            return search(ctx, query, company, versions)
        except Exception as e:
            log.warning("문서 검색 실패(작업 %s)", ctx.job_id, exc_info=True)
            raise SearchUnavailable from e

    return call


def make_sources(client: RetrievalClient, embedder: QueryEmbedder | None) -> CardPlanSources:
    search = _optional_search(document_search(client, embedder)) if embedder is not None else (lambda *a, **k: [])
    return CardPlanSources(financials=_tool(client, "query_financials"), chart=chart_source(client), search=search,
                           news=_optional_tool(client, "search_news", {"articles": []}),
                           tables=_optional_tool(client, "search_document_tables", {"tables": []}))
