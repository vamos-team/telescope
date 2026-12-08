"""retrieval MCP 도구를 카드 구성 자료 함수로 잇는다. 범위는 ctx의 연결 헤더로만 간다(analysis/retrieval.py)."""

from __future__ import annotations

import logging
from typing import Any

from job_shell.jobs.pipeline import JobContext, PipelineError

from analysis.retrieval import RetrievalClient, RetrievalError, chart_source, document_search
from card_plan.gather import CardPlanSources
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


def _news_tool(client: RetrievalClient):
    """뉴스는 카드가 아니라 이유의 참고 자료라, 조회가 안 되면(예전 판에 news 스키마가 없음, 시간 초과) 작업을 실패시키지 않고
    unavailable로 알린다. gather가 경고를 남긴다."""

    def call(ctx: JobContext, args: dict[str, Any]) -> dict[str, Any]:
        try:
            return client.call(ctx, "search_news", args)
        except Exception:
            log.warning("뉴스 조회 실패(작업 %s)", ctx.job_id, exc_info=True)
            return {"articles": [], "unavailable": True}

    return call


def make_sources(client: RetrievalClient, embedder: QueryEmbedder | None) -> CardPlanSources:
    search = document_search(client, embedder) if embedder is not None else (lambda *a, **k: [])
    return CardPlanSources(financials=_tool(client, "query_financials"), chart=chart_source(client),
                           search=search, news=_news_tool(client))
