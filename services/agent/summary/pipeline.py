"""요약 에이전트(SUMMARY) 파이프라인 진입점: expand → compute → write → verify."""

from __future__ import annotations

import logging
from typing import Any

from analysis.llm import LLM
from job_shell.jobs.pipeline import JobContext, PipelineError

from summary.charts import build_charts, chart_options
from summary.compute import compute
from summary.expand import MAX_LINES, SummarySources, expand
from summary.verify import EMPTY_AFTER_VERIFY_MESSAGE, verify
from summary.write import SummaryDraft, write_summary

log = logging.getLogger(__name__)

MAX_SELECTED_CARDS = 50


def _validate_payload(payload: dict[str, Any]) -> None:
    # 사용자 지시(instruction)는 받지 않는다(#660). 전환 기간에 예전 요청이 보내도 읽지 않는다
    selected = payload.get("selected_card_ids")
    if not isinstance(selected, list) or not selected:
        raise PipelineError("요약할 근거 카드를 하나 이상 골라 주세요.")
    if len(selected) > MAX_SELECTED_CARDS:
        raise PipelineError(f"한 번에 고를 수 있는 카드는 최대 {MAX_SELECTED_CARDS}개입니다.")


def build_summary(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    sources: SummarySources,
    llm: LLM,
    max_lines: int = MAX_LINES,
) -> dict[str, Any]:
    """`(JobContext, payload) -> dict` 파이프라인 함수(docs/ai/agent-summary.md)."""
    _validate_payload(payload)
    canvas = payload.get("canvas") or {}
    all_cards = [c for c in canvas.get("cards") or [] if isinstance(c, dict) and c.get("id")]

    expanded = expand(ctx, payload, sources, max_lines=max_lines)
    active_table_ids = set(expanded["used_card_ids"]) | set(expanded["expanded_source_card_ids"])
    facts = compute(expanded["lines"], all_cards, active_table_ids)

    # 차트 허용 목록: 고른 카드의 회사·계정·기간으로 만들 수 있는 프리셋만(판과 차트 자료 함수가 있을 때)
    options = chart_options(expanded["lines"], expanded["dash_charts"]) if sources.charts and ctx.data_version else []

    def write(rewrite_of: tuple[SummaryDraft, list[str]] | None = None) -> tuple[SummaryDraft, str]:
        return write_summary(
            llm,
            quarter=canvas.get("quarter"),
            lines=expanded["lines"],
            facts=facts,
            links=expanded["links"],
            chart_options=options,
            opinion_lines=expanded["opinion_lines"],
            rewrite_of=rewrite_of,
        )

    def check(draft: SummaryDraft, prompt_hash: str, notes: list[str]) -> dict[str, Any] | None:
        """초안을 확인한 결과. 본문이 모두 지워지면 None(지운 문장의 이유는 notes에 남는다)."""
        charts, dropped_charts = build_charts(ctx, draft.charts, options, sources.charts)
        try:
            return verify(
                draft,
                lines=expanded["lines"],
                facts=facts,
                used_card_ids=expanded["used_card_ids"],
                expanded_source_card_ids=expanded["expanded_source_card_ids"],
                skipped=expanded["skipped"],
                warnings=expanded["warnings"],
                data_version_id=ctx.data_version.id if ctx.data_version else None,  # K1: 서버가 고정한 판
                prompt_hash=prompt_hash,
                charts=charts,
                dropped_charts=dropped_charts,
                dropped_sentences=notes,
                card_cites=expanded["card_cites"],
                filtered_doc_sentences=expanded["filtered_doc_sentences"],
                truncated_docs=expanded["truncated_docs"],
                opinion_lines=expanded["opinion_lines"],
            )
        except PipelineError:
            return None

    draft, prompt_hash = write()
    notes: list[str] = []
    first = check(draft, prompt_hash, notes)
    if first is not None:
        return first
    if not notes:
        raise PipelineError(EMPTY_AFTER_VERIFY_MESSAGE)  # 지운 문장이 없으면(빈 본문) 다시 써도 알려 줄 이유가 없다

    # 본문 문장이 모두 지워졌으면 이유를 알려 한 번만 다시 쓰게 한다
    log.info("요약 초안의 본문 문장 %d개가 모두 빠져 한 번 다시 씁니다(작업 %s)", len(notes), ctx.job_id)
    try:
        second = check(*write((draft, notes)), [])
    except PipelineError as e:
        log.info("요약 다시 쓰기에 실패했습니다(작업 %s): %s", ctx.job_id, e.user_message)
        second = None
    if second is None:
        raise PipelineError(EMPTY_AFTER_VERIFY_MESSAGE)
    return second
