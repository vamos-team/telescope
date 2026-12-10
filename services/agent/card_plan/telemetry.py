from __future__ import annotations

import logging
from contextvars import ContextVar, Token
from dataclasses import dataclass
from typing import Any

log = logging.getLogger(__name__)


@dataclass
class LLMUsage:
    job_id: str = ""
    calls: int = 0
    seconds: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0


_CURRENT_USAGE: ContextVar[LLMUsage | None] = ContextVar("card_plan_llm_usage", default=None)


def begin_llm_usage(job_id: str | int = "") -> tuple[LLMUsage, Token[LLMUsage | None]]:
    usage = LLMUsage(job_id=str(job_id))
    return usage, _CURRENT_USAGE.set(usage)


def end_llm_usage(token: Token[LLMUsage | None]) -> None:
    _CURRENT_USAGE.reset(token)


def _value(usage: Any, *names: str) -> int:
    for name in names:
        value = usage.get(name) if isinstance(usage, dict) else getattr(usage, name, None)
        if isinstance(value, int) and value >= 0:
            return value
    return 0


def record_llm_call(model: str, elapsed_seconds: float, response_usage: Any = None) -> None:
    current = _CURRENT_USAGE.get()
    if current is None:
        return
    current.calls += 1
    elapsed = max(0.0, elapsed_seconds)
    input_tokens = _value(response_usage, "prompt_tokens", "input_tokens")
    output_tokens = _value(response_usage, "completion_tokens", "output_tokens")
    current.seconds += elapsed
    current.input_tokens += input_tokens
    current.output_tokens += output_tokens
    log.info(
        "CARD_PLAN LLM_CALL job_id=%s call=%d model=%s duration_seconds=%.3f input_tokens=%d output_tokens=%d",
        current.job_id, current.calls, model, elapsed, input_tokens, output_tokens,
    )
