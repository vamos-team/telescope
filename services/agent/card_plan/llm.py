"""LLM 호출.

- `call_json`: 문장 해석(①)처럼 JSON 하나를 받는 호출. 검토(analysis/llm.py)와 같은 동작에, 지침 폴더만 card_plan/prompts로 바꾼다.
- `ToolLLM`: 도구 호출 루프(②)가 부르는 함수. (messages, 도구 정의, tool_choice) → 어시스턴트 메시지.
  공급자는 OpenAI Responses API다(`make_openai_tool_llm`). 시험은 가짜 함수를 넣는다.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any, TypeVar

from job_shell.jobs.pipeline import PipelineError
from job_shell.metrics import record_llm
from pydantic import BaseModel, ValidationError

from analysis import companies
from analysis.llm import LLM
from prediction.llm_usage import record_call

log = logging.getLogger(__name__)

PROMPT_DIR = Path(__file__).parent / "prompts"
M = TypeVar("M", bound=BaseModel)
TOOL_LLM_FAILED = "관련 카드를 찾지 못했습니다. 잠시 뒤 다시 시도하세요."

__all__ = ["LLM", "ToolCall", "ToolLLM", "Reply", "call_json", "make_openai_tool_llm", "system_prompt"]


def system_prompt(step: str) -> str:
    """공통 규칙 뒤에 단계 지침을 붙이고, 업종 자리를 지금 작업의 업종으로 채운다(#917)."""
    return companies.fill_industry(_system_template(step))


@cache
def _system_template(step: str) -> str:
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


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str  # JSON 글


@dataclass(frozen=True)
class Reply:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)

    def as_message(self) -> dict[str, Any]:
        """대화 기록에 다시 넣을 어시스턴트 메시지(OpenAI chat 모양)."""
        msg: dict[str, Any] = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            msg["tool_calls"] = [{"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}
                                 for c in self.tool_calls]
        return msg


# (messages, 도구 정의, tool_choice) → 어시스턴트 답. tool_choice는 "auto" 또는 도구 하나를 강제하는 이름
ToolLLM = Callable[[list[dict[str, Any]], list[dict[str, Any]], str], Reply]


def _responses_input(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """루프의 대화 기록(chat 모양)을 Responses API 입력 항목으로 바꾼다. 루프와 시험은 chat 모양을 그대로 쓴다."""
    items: list[dict[str, Any]] = []
    for m in messages:
        if m["role"] == "tool":
            items.append({"type": "function_call_output", "call_id": m["tool_call_id"], "output": m["content"]})
            continue
        if m.get("content"):
            items.append({"role": m["role"], "content": m["content"]})
        for c in m.get("tool_calls") or []:
            items.append({"type": "function_call", "call_id": c["id"], "name": c["function"]["name"],
                          "arguments": c["function"]["arguments"]})
    return items


def _responses_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """chat 모양 도구 정의({"type", "function": {...}})를 Responses API 모양(한 단계 평평함)으로 바꾼다."""
    return [{"type": "function", "name": t["function"]["name"], "description": t["function"].get("description", ""),
             "parameters": t["function"]["parameters"], "strict": False} for t in tools]


def make_openai_tool_llm(
    client: Any,
    model: str,
    on_call: Callable[[str, float, object | None], None] | None = None,
) -> ToolLLM:
    """OpenAI Responses API로 부른다(#615).

    추론 모델(예: gpt-6.2-sol)은 chat completions에서 도구 호출을 받지 않는다(400, reasoning_effort와 도구를 함께 못 씀).
    대화 상태는 서버에 남기지 않고(store=False) 매번 기록 전체를 보낸다.
    """

    def llm(messages: list[dict[str, Any]], tools: list[dict[str, Any]], tool_choice: str) -> Reply:
        choice: Any = "auto" if tool_choice == "auto" else {"type": "function", "name": tool_choice}
        started = time.monotonic()
        try:
            resp = client.responses.create(model=model, input=_responses_input(messages),
                                           tools=_responses_tools(tools), tool_choice=choice, store=False)
        except Exception as e:
            # 오류 원문에는 키 일부가 들어갈 수 있어(401) 종류와 상태 코드만 남긴다
            record_llm(model, started, failed=True)
            if on_call is not None:
                on_call(model, time.monotonic() - started, None)
            log.warning("카드 구성 LLM 호출 실패: %s status=%s", type(e).__name__, getattr(e, "status_code", None))
            raise PipelineError(TOOL_LLM_FAILED) from None
        usage = getattr(resp, "usage", None)
        record_llm(model, started, usage)
        record_call(messages, usage)
        if on_call is not None:
            on_call(model, time.monotonic() - started, usage)
        calls: list[ToolCall] = []
        texts: list[str] = []
        for item in resp.output or []:
            if item.type == "function_call":
                calls.append(ToolCall(id=item.call_id, name=item.name, arguments=item.arguments or "{}"))
            elif item.type == "message":
                texts += [c.text for c in item.content or [] if getattr(c, "type", None) == "output_text"]
        return Reply(content="".join(texts) or None, tool_calls=calls)

    return llm
