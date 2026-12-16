"""Claude(Anthropic Messages API) 연결(#983).

OpenAI 연결(`prediction.llm.make_openai_llm`, `card_plan.llm.make_openai_tool_llm`)과 같은 함수 모양을 만든다.
파이프라인과 시험은 chat 모양 대화 기록(system·user·assistant·tool 메시지)을 그대로 쓰고, 여기서 Messages API 모양으로 바꾼다.

- JSON 출력: `output_config.format`(json_schema)으로 받는다. Claude가 받지 않는 제약(minLength 등)은 SDK의
  `transform_schema`가 설명 문구로 옮기고, 실제 검증은 지금처럼 호출하는 쪽이 pydantic으로 한다.
- 도구 호출: 최신 모델(Opus 5.5 등)은 특정 도구 강제(tool_choice any·tool)를 400으로 거절한다. 그래서 강제 요청도
  auto로 보내고, 루프가 이미 붙이는 마감 지시("submit_…을 불러")로 이끈다. 도구 목록은 바꾸지 않는다.
- thinking 블록은 대화 기록에 다시 넣지 않는다. 모두 빼는 것은 API가 허용하고(중간 것만 빼면 400), 기록을 다시 만들 때
  블록 서명과 앞부분이 어긋날 위험이 없다. 대신 도구 호출 사이에 이전 추론은 이어지지 않는다.
- 프롬프트 캐시(#1007): Claude는 앞부분 재사용을 `cache_control`로 켜야 한다(OpenAI는 자동). system 지침 끝에 늘 표시해
  작업끼리 지침(도구 정의 포함)을 다시 쓰고, 도구 호출 루프는 요청 전체에도 자동 표시(top-level)를 달아 매 호출이 바로 앞 대화를
  캐시에서 읽게 한다. JSON 호출은 사용자 입력이 매번 달라 끝까지 캐시하면 쓰기 비용만 늘어서 지침만 표시한다.
  캐시는 앞부분이 한 글자라도 바뀌면 깨지므로, 대화 기록을 덧붙이기만 하고 변환(`to_messages`)은 같은 입력에 같은 결과를 낸다.
- usage는 OpenAI 응답과 같은 이름(input_tokens·output_tokens·input_tokens_details.cached_tokens)으로 맞춰 넘긴다.
  Claude의 input_tokens에는 캐시로 읽은 토큰이 빠져 있어 더한다. 지표 코드(record_llm·record_call·telemetry)는 그대로 쓴다.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

from job_shell.jobs.pipeline import PipelineError
from job_shell.metrics import record_llm

from card_plan.llm import TOOL_LLM_FAILED, Reply, ToolCall, ToolLLM
from prediction.llm import LLM_FAILED
from prediction.llm_usage import record_call
from prediction.questions import LLM

log = logging.getLogger(__name__)

# 응답 하나의 출력 상한(thinking 포함). 스트리밍 없이 받으므로 SDK 시간 제한 안에서 끝날 크기로 둔다
MAX_TOKENS = 16000
# 프롬프트 캐시 표시(#1007). 기본 수명 5분
CACHE = {"type": "ephemeral"}

OnCall = Callable[[str, float, object | None], None]


def to_messages(messages: list[dict[str, Any]]) -> tuple[str | None, list[dict[str, Any]]]:
    """chat 모양 대화 기록을 (system, Messages API messages)로 바꾼다.

    - 맨 앞 system 메시지들은 top-level system으로 모은다. 뒤에 오는 system은 그대로 둔다(대화 중 system 메시지)
    - assistant의 tool_calls는 tool_use 블록, tool 메시지는 user 메시지의 tool_result 블록이 된다.
      이어진 tool 결과는 한 user 메시지에 모은다(병렬 호출의 결과는 한 메시지로 돌려줘야 한다)
    - 내용도 도구 호출도 없는 assistant 메시지는 뺀다(빈 메시지는 API가 받지 않는다)
    """
    system: list[str] = []
    out: list[dict[str, Any]] = []
    for m in messages:
        role = m["role"]
        if role == "system" and not out:
            if m.get("content"):
                system.append(m["content"])
            continue
        if role == "tool":
            block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m.get("content") or ""}
            last = out[-1] if out else None
            if last and last["role"] == "user" and isinstance(last["content"], list) \
                    and all(b.get("type") == "tool_result" for b in last["content"]):
                last["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
            continue
        if role == "assistant":
            blocks: list[dict[str, Any]] = []
            if m.get("content"):
                blocks.append({"type": "text", "text": m["content"]})
            for c in m.get("tool_calls") or []:
                fn = c["function"]
                blocks.append({"type": "tool_use", "id": c["id"], "name": fn["name"],
                               "input": _arguments(fn.get("arguments"))})
            if blocks:
                out.append({"role": "assistant", "content": blocks})
            continue
        out.append({"role": role, "content": m.get("content") or ""})
    return ("\n\n".join(system) or None), out


def _arguments(raw: Any) -> dict[str, Any]:
    """도구 인자(JSON 글)를 객체로 되돌린다. 깨진 글은 빈 객체로 둔다(그 호출의 결과 메시지가 이미 오류를 알렸다)."""
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def to_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """chat 모양 도구 정의({"type": "function", "function": {...}})를 Messages API 모양으로 바꾼다."""
    return [{"name": t["function"]["name"], "description": t["function"].get("description", ""),
             "input_schema": t["function"].get("parameters") or {"type": "object", "properties": {}}}
            for t in tools]


def usage_of(resp: Any) -> SimpleNamespace | None:
    """응답 usage를 OpenAI와 같은 이름으로 맞춘다. 입력 토큰은 캐시로 읽고 쓴 토큰까지 더한 전체 수다."""
    u = getattr(resp, "usage", None)
    if u is None:
        return None
    read = getattr(u, "cache_read_input_tokens", None) or 0
    written = getattr(u, "cache_creation_input_tokens", None) or 0
    return SimpleNamespace(input_tokens=(getattr(u, "input_tokens", 0) or 0) + read + written,
                           output_tokens=getattr(u, "output_tokens", 0) or 0,
                           input_tokens_details=SimpleNamespace(cached_tokens=read),
                           cache_read_input_tokens=read, cache_creation_input_tokens=written)


_SECRET = re.compile(r"sk-[A-Za-z0-9_\-]{4,}")
MAX_DETAIL_CHARS = 300


def error_detail(e: Exception) -> str:
    """API가 돌려준 오류 본문의 종류·메시지(예: 잔액 부족, 모델 없음)를 로그용으로 꺼낸다.

    API 오류 본문(error.type·error.message)만 쓴다. 다른 예외의 글은 요청 내용이 섞일 수 있어 남기지 않는다.
    Anthropic 오류 메시지에는 키가 들어가지 않지만, 혹시 섞여도 `sk-…` 모양은 가리고 길이를 자른다.
    """
    body = getattr(e, "body", None)
    err = body.get("error") if isinstance(body, dict) else None
    if not isinstance(err, dict):
        return ""
    detail = f"{err.get('type') or ''}: {err.get('message') or ''}".strip(": ")
    return _SECRET.sub("sk-***", detail)[:MAX_DETAIL_CHARS]


def _texts(resp: Any) -> str:
    return "".join(getattr(b, "text", "") or "" for b in getattr(resp, "content", None) or [] if b.type == "text")


def _call(client: Any, model: str, messages: list[dict[str, Any]], on_call: OnCall | None, fail: str,
          what: str, **body: Any) -> Any:
    """Messages API를 한 번 부르고 지표를 남긴다. 실패·거절(refusal)은 PipelineError(fail)로 바꾼다."""
    system, converted = to_messages(messages)
    if system:
        # 지침 끝에 캐시 표시: 도구 정의가 지침보다 앞에 놓이므로 도구 정의까지 함께 캐시된다
        body["system"] = [{"type": "text", "text": system, "cache_control": CACHE}]
    started = time.monotonic()
    try:
        resp = client.messages.create(model=model, max_tokens=MAX_TOKENS, messages=converted, **body)
    except Exception as e:
        record_llm(model, started, failed=True)
        if on_call is not None:
            on_call(model, time.monotonic() - started, None)
        log.warning("%s LLM 호출 실패(anthropic): %s status=%s request_id=%s %s", what, type(e).__name__,
                    getattr(e, "status_code", None), getattr(e, "request_id", None), error_detail(e))
        raise PipelineError(fail) from None
    usage = usage_of(resp)
    refused = getattr(resp, "stop_reason", None) == "refusal"
    # 거절도 토큰은 청구되므로 usage는 남기고, 지연 지표는 실패로 센다(#983 리뷰)
    record_llm(model, started, usage, failed=refused)
    record_call(messages, usage)
    if on_call is not None:
        on_call(model, time.monotonic() - started, usage)
    if refused:
        category = getattr(getattr(resp, "stop_details", None), "category", None)
        log.warning("%s LLM이 답을 거절했습니다(anthropic): category=%s", what, category)
        raise PipelineError(fail)
    return resp


def make_claude_llm(client: Any, model: str, on_call: OnCall | None = None) -> LLM:
    """`make_openai_llm`과 같은 모양. 모양이 틀린 출력(JSON이 아님)은 글 그대로 돌려줘 호출하는 쪽이 다시 부르게 한다."""
    from anthropic import transform_schema

    def llm(messages: list[dict[str, str]], schema: dict[str, Any]) -> Any:
        body: dict[str, Any] = {}
        if schema:
            body["output_config"] = {"format": {"type": "json_schema", "schema": transform_schema(schema)}}
        resp = _call(client, model, messages, on_call, LLM_FAILED, "JSON", **body)
        content = _texts(resp)
        try:
            return json.loads(content)
        except ValueError:
            return content

    llm.model = model
    return llm


def make_claude_tool_llm(client: Any, model: str, on_call: OnCall | None = None) -> ToolLLM:
    """`make_openai_tool_llm`과 같은 모양. tool_choice가 도구 이름이어도 auto로 보낸다(모듈 설명 참고)."""

    def llm(messages: list[dict[str, Any]], tools: list[dict[str, Any]], tool_choice: str) -> Reply:
        body: dict[str, Any] = {}
        if tools:
            body["tools"] = to_tools(tools)
            body["tool_choice"] = {"type": "auto"}
        # 요청 전체에도 자동 캐시 표시: 맨 끝 블록까지 캐시해 다음 호출이 이번 대화 전체를 캐시에서 읽는다(#1007)
        body["cache_control"] = CACHE
        resp = _call(client, model, messages, on_call, TOOL_LLM_FAILED, "도구 호출", **body)
        calls = [ToolCall(id=b.id, name=b.name, arguments=json.dumps(b.input or {}, ensure_ascii=False))
                 for b in resp.content or [] if b.type == "tool_use"]
        return Reply(content=_texts(resp) or None, tool_calls=calls)

    return llm
