"""주장 만들기(CLAIM) 파이프라인 진입점: expand → compute → write → verify."""

from __future__ import annotations

from typing import Any

from analysis.llm import LLM
from job_shell.jobs.pipeline import JobContext, PipelineError

from claim.compute import compute
from claim.expand import MAX_LINES, ClaimSources, expand
from claim.verify import verify
from claim.write import write_claim

MAX_SELECTED_CARDS = 50
MAX_USER_PROMPT_LENGTH = 2000


def _validate_payload(payload: dict[str, Any]) -> str:
    user_prompt = payload.get("user_prompt")
    if not isinstance(user_prompt, str) or not user_prompt.strip():
        raise PipelineError("세우고 싶은 주장의 방향(userPrompt)을 입력해 주세요.")
    prompt = user_prompt.strip()
    if len(prompt) > MAX_USER_PROMPT_LENGTH:
        raise PipelineError(f"주장 방향은 {MAX_USER_PROMPT_LENGTH}자 이하로 입력해 주세요.")

    selected = payload.get("selected_card_ids")
    if not isinstance(selected, list) or not selected:
        raise PipelineError("주장의 근거로 쓸 카드를 하나 이상 골라 주세요.")
    if len(selected) > MAX_SELECTED_CARDS:
        raise PipelineError(f"한 번에 고를 수 있는 카드는 최대 {MAX_SELECTED_CARDS}개입니다.")
    return prompt


def build_claim(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    sources: ClaimSources,
    llm: LLM,
    max_lines: int = MAX_LINES,
) -> dict[str, Any]:
    """`(JobContext, payload) -> dict` 파이프라인 함수(docs/ai/agent-claim.md)."""
    user_prompt = _validate_payload(payload)
    canvas = payload.get("canvas") or {}
    all_cards = [c for c in canvas.get("cards") or [] if isinstance(c, dict) and c.get("id")]

    expanded = expand(ctx, payload, sources, max_lines=max_lines)
    active_table_ids = set(expanded["used_card_ids"]) | set(expanded["expanded_source_card_ids"])
    facts = compute(expanded["lines"], all_cards, active_table_ids)

    draft, prompt_hash = write_claim(
        llm,
        quarter=canvas.get("quarter"),
        lines=expanded["lines"],
        facts=facts,
        memos=expanded["memos"],
        links=expanded["links"],
        user_prompt=user_prompt,
    )

    data_version = payload.get("data_version") or {}
    return verify(
        draft,
        lines=expanded["lines"],
        facts=facts,
        memos=expanded["memos"],
        user_prompt=user_prompt,
        used_card_ids=expanded["used_card_ids"],
        expanded_source_card_ids=expanded["expanded_source_card_ids"],
        skipped=expanded["skipped"],
        warnings=expanded["warnings"],
        data_version_id=data_version.get("id"),
        prompt_hash=prompt_hash,
    )
