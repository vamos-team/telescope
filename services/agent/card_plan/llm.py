"""LLM 호출: 검토(analysis/llm.py)의 call_json과 같은 동작에, 지침 폴더만 card_plan/prompts로 바꾼다."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any, TypeVar

from job_shell.jobs.pipeline import PipelineError
from pydantic import BaseModel, ValidationError

from analysis.llm import LLM

PROMPT_DIR = Path(__file__).parent / "prompts"
M = TypeVar("M", bound=BaseModel)

__all__ = ["LLM", "call_json", "system_prompt"]


@cache
def system_prompt(step: str) -> str:
    common = (PROMPT_DIR / "system.md").read_text(encoding="utf-8").strip()
    body = (PROMPT_DIR / f"{step}.md").read_text(encoding="utf-8").strip()
    return f"{common}\n\n{body}\n"


def call_json(llm: LLM, step: str, data: dict[str, Any], model: type[M], fail_message: str) -> M:
    """모양이 틀리면 이유를 알려 한 번 다시 부른다. 또 틀리면 PipelineError."""
    messages = [
        {"role": "system", "content": system_prompt(step)},
        {"role": "user", "content": json.dumps(data, ensure_ascii=False, default=str)},
    ]
    schema = model.model_json_schema()
    for attempt in range(2):
        raw = llm(messages, schema)
        try:
            return model.model_validate(raw)
        except ValidationError as e:
            reason = json.dumps([{"loc": err["loc"], "msg": err["msg"]} for err in e.errors()[:5]],
                                ensure_ascii=False, default=str)
        if attempt == 0:
            messages = [
                *messages,
                {"role": "assistant", "content": json.dumps(raw, ensure_ascii=False, default=str)},
                {"role": "user", "content": f"출력이 지침과 맞지 않습니다: {reason}. 지침의 출력 형식에 맞춰 다시 쓰세요."},
            ]
    raise PipelineError(fail_message)
