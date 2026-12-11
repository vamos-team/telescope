"""LLM 호출 공통 코드: 지침 md 로더와 JSON 출력 확인.

LLM은 질문 예측(prediction/questions.py)과 같은 모양의 함수로 주입받는다. 공급자는 여기서 정하지 않는다.
"""

import json
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any, TypeVar

from job_shell.jobs.pipeline import PipelineError
from pydantic import BaseModel, ValidationError

from analysis import companies

# (messages, JSON 스키마) → 파싱한 JSON. prediction.questions.LLM과 같은 모양
LLM = Callable[[list[dict[str, str]], dict[str, Any]], Any]

PROMPT_DIR = Path(__file__).parent / "prompts"
M = TypeVar("M", bound=BaseModel)


def system_prompt(step: str) -> str:
    """공통 규칙(system.md) 뒤에 단계별 지침을 붙이고, 업종 자리를 지금 작업의 업종으로 채운다(#917)."""
    return companies.fill_industry(_system_template(step))


@cache
def _system_template(step: str) -> str:
    """파일에서 한 번만 읽는다(업종 자리는 비워 둔 채)."""
    common = (PROMPT_DIR / "system.md").read_text(encoding="utf-8").strip()
    body = (PROMPT_DIR / f"{step}.md").read_text(encoding="utf-8").strip()
    return f"{common}\n\n{body}\n"


def call_json(
    llm: LLM,
    step: str,
    data: dict[str, Any],
    model: type[M],
    check: Callable[[M], str | None] | None = None,
    fail_message: str = "검토 결과를 만들지 못했습니다.",
) -> M:
    """모양이 틀리거나 check가 이유를 돌려주면 그 이유를 알려 한 번 다시 부른다. 또 틀리면 PipelineError."""
    messages = [
        {"role": "system", "content": system_prompt(step)},
        {"role": "user", "content": json.dumps(data, ensure_ascii=False, default=str)},
    ]
    schema = model.model_json_schema()
    for attempt in range(2):
        raw = llm(messages, schema)
        try:
            out = model.model_validate(raw)
            reason = check(out) if check else None
        except ValidationError as e:
            out, reason = None, json.dumps(
                [{"loc": err["loc"], "msg": err["msg"]} for err in e.errors()[:5]], ensure_ascii=False, default=str
            )
        if reason is None and out is not None:
            return out
        if attempt == 1:
            break
        messages = [
            *messages,
            {"role": "assistant", "content": json.dumps(raw, ensure_ascii=False, default=str)},
            {"role": "user", "content": f"출력이 지침과 맞지 않습니다: {reason}. 지침의 출력 형식에 맞춰 다시 쓰세요."},
        ]
    raise PipelineError(fail_message)
