"""정리 에이전트(SUMMARY) 파이프라인 진입점: expand → compute → write → verify."""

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
MAX_INSTRUCTION_LENGTH = 2000


def _validate_payload(payload: dict[str, Any]) -> str:
    instruction = payload.get("instruction")
    if not isinstance(instruction, str) or not instruction.strip():
        raise PipelineError("어떻게 정리할지 지시를 입력해 주세요.")
    prompt = instruction.strip()
    if len(prompt) > MAX_INSTRUCTION_LENGTH:
        raise PipelineError(f"지시는 {MAX_INSTRUCTION_LENGTH}자 이하로 입력해 주세요.")

    selected = payload.get("selected_card_ids")
    if not isinstance(selected, list) or not selected:
        raise PipelineError("정리할 근거 카드를 하나 이상 골라 주세요.")
    if len(selected) > MAX_SELECTED_CARDS:
        raise PipelineError(f"한 번에 고를 수 있는 카드는 최대 {MAX_SELECTED_CARDS}개입니다.")
    return prompt


def build_summary(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    sources: SummarySources,
    llm: LLM,
    max_lines: int = MAX_LINES,
) -> dict[str, Any]:
    """`(JobContext, payload) -> dict` 파이프라인 함수(docs/ai/agent-summary.md)."""
    instruction = _validate_payload(payload)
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
            memos=expanded["memos"],
            links=expanded["links"],
            instruction=instruction,
            chart_options=options,
            rewrite_of=rewrite_of,
        )

    def check(draft: SummaryDraft, prompt_hash: str, notes: list[str]) -> dict[str, Any] | None:
        """초안을 확인한 결과. 주장과 본문이 모두 비면 None(빠진 주장의 이유는 notes에 남는다)."""
        charts, dropped_charts = build_charts(ctx, draft.charts, options, sources.charts)
        try:
            return verify(
                draft,
                lines=expanded["lines"],
                facts=facts,
                memos=expanded["memos"],
                instruction=instruction,
                used_card_ids=expanded["used_card_ids"],
                expanded_source_card_ids=expanded["expanded_source_card_ids"],
                skipped=expanded["skipped"],
                warnings=expanded["warnings"],
                data_version_id=ctx.data_version.id if ctx.data_version else None,  # K1: 서버가 고정한 판
                prompt_hash=prompt_hash,
                charts=charts,
                dropped_charts=dropped_charts,
                dropped_claims=notes,
            )
        except PipelineError:
            return None

    draft, prompt_hash = write()
    notes: list[str] = []
    first = check(draft, prompt_hash, notes)
    if not draft.claims or (first and first["summary"]["claims"]):
        if first is None:
            raise PipelineError(EMPTY_AFTER_VERIFY_MESSAGE)
        return first

    # 초안의 주장이 하나도 남지 않았으면 이유를 알려 한 번만 다시 쓰게 한다. 다시 쓰기가 실패하거나 더 나쁘면
    # 첫 초안의 확인된 결과(본문)를 그대로 쓴다. 다시 쓰기가 정상 결과를 실패로 바꾸지 않게 한다
    log.info("정리 초안의 주장 %d개가 모두 빠져 한 번 다시 씁니다(작업 %s)", len(draft.claims), ctx.job_id)
    try:
        second = check(*write((draft, notes)), [])
    except PipelineError as e:
        log.info("정리 다시 쓰기에 실패해 첫 초안의 결과를 씁니다(작업 %s): %s", ctx.job_id, e.user_message)
        second = None
    if second and (second["summary"]["claims"] or first is None):
        return second
    if first is None:
        raise PipelineError(EMPTY_AFTER_VERIFY_MESSAGE)
    return first
