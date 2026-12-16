"""LLM 입력이 어느 부분에서 오는지 재는 지표(#746).

`llm_tokens_total`은 작업 종류별 합계만 알려준다. 호출 하나의 입력이 지침, 사용자 입력, 도구 결과, 대화 기록 중 어디서 큰지 알려고
호출마다 부분별 글자 수를 센다. 글자 수는 토큰의 대용이다. 같은 작업 종류에서 `llm_input_chars_total`과 `llm_tokens_total{kind="input"}`을 나누면
토큰당 글자 수를 얻어 부분별 토큰으로 바꿀 수 있다.

- `llm_input_chars_total{job_type,part}`: 부분별 입력 글자 수. part는 `system`, `assistant`, `tool:<도구 이름>`, `user`,
  사용자 입력이 JSON 객체면 `user:<최상위 키>`다
- `llm_input_tokens_per_call{job_type}`: 호출 하나의 입력 토큰 분포
- `llm_cached_input_tokens_total{job_type}`: 입력 토큰 중 앞부분 재사용(프롬프트 캐시)으로 읽은 수(OpenAI 자동, Claude는 #1007의 표시). `llm_tokens_total{kind="input"}`과 나눠 캐시 비율을 본다
- `llm_cache_write_input_tokens_total{job_type}`: Claude가 캐시에 새로 쓴 입력 토큰 수(#1007). 쓰기는 기본 입력값의 1.25배, 읽기는 0.1배로 청구된다
- `llm_calls_by_turn_total{job_type,turn}`: 한 작업 안에서 몇 번째 호출인지(도구 결과가 쌓이면 뒤 호출이 커진다). turn은 도구 결과 수를 뜻한다

예(Grafana·Prometheus):
    sum by (part) (increase(llm_input_chars_total{job_type="card-plan"}[7d]))
    sum(increase(llm_input_chars_total{job_type="card-plan"}[7d])) / sum(increase(llm_tokens_total{job_type="card-plan",kind="input"}[7d]))

지표를 남기다 생긴 오류는 LLM 호출을 막지 않는다.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from job_shell.metrics import CURRENT_JOB_TYPE
from prometheus_client import Counter, Histogram

log = logging.getLogger(__name__)

INPUT_CHARS = Counter("llm_input_chars_total", "LLM 입력 글자 수(부분별)", ("job_type", "part"))
INPUT_TOKENS_PER_CALL = Histogram("llm_input_tokens_per_call", "LLM 호출 하나의 입력 토큰 수", ("job_type",),
                                  buckets=(500, 1000, 2000, 4000, 8000, 16000, 32000, 64000, 128000))
CACHED_TOKENS = Counter("llm_cached_input_tokens_total", "캐시로 처리된 LLM 입력 토큰 수", ("job_type",))
CACHE_WRITE_TOKENS = Counter("llm_cache_write_input_tokens_total", "캐시에 새로 쓴 LLM 입력 토큰 수(Claude, 기본 입력값의 1.25배로 청구)",
                             ("job_type",))
CALLS_BY_TURN = Counter("llm_calls_by_turn_total", "LLM 호출 수(대화 안 도구 결과 수별)", ("job_type", "turn"))

MAX_USER_KEYS = 20
_KEY = re.compile(r"^\w{1,30}$")
_MAX_TURN_LABEL = 10


def _size(content: Any) -> int:
    if content is None:
        return 0
    return len(content) if isinstance(content, str) else len(json.dumps(content, ensure_ascii=False, default=str))


def _user_parts(content: Any) -> dict[str, int]:
    """사용자 입력이 JSON 객체면 최상위 키별 글자 수. 감싸는 글(`<input>…</input>`)은 걷어 낸다. 아니면 통째로 user."""
    total = _size(content)
    if isinstance(content, str):
        start, end = content.find("{"), content.rfind("}")
        if 0 <= start < end:
            try:
                obj = json.loads(content[start:end + 1])
            except ValueError:
                obj = None
            if isinstance(obj, dict) and 0 < len(obj) <= MAX_USER_KEYS and all(_KEY.match(str(k)) for k in obj):
                parts = {f"user:{k}": _size(json.dumps(v, ensure_ascii=False, default=str)) for k, v in obj.items()}
                rest = total - sum(parts.values())
                if rest > 0:
                    parts["user"] = rest
                return parts
    return {"user": total}


def input_parts(messages: list[dict[str, Any]]) -> dict[str, int]:
    """대화 기록을 부분별 글자 수로 나눈다. 도구 결과는 그 결과를 부른 도구 이름으로 센다."""
    tool_names: dict[str, str] = {}
    parts: dict[str, int] = {}

    def add(part: str, n: int) -> None:
        if n:
            parts[part] = parts.get(part, 0) + n

    for m in messages:
        role = m.get("role")
        if role == "tool":
            add(f"tool:{tool_names.get(m.get('tool_call_id'), 'unknown')}", _size(m.get("content")))
        elif role == "user":
            for part, n in _user_parts(m.get("content")).items():
                add(part, n)
        else:
            add("system" if role == "system" else "assistant", _size(m.get("content")))
            for c in m.get("tool_calls") or []:
                tool_names[c.get("id")] = (c.get("function") or {}).get("name") or "unknown"
                add("assistant", _size((c.get("function") or {}).get("arguments")))
    return parts


def record_call(messages: list[dict[str, Any]], usage: object = None) -> None:
    """LLM 호출이 성공한 뒤 부른다. messages는 보낸 대화 기록, usage는 응답의 usage."""
    try:
        job_type = CURRENT_JOB_TYPE.get()
        for part, n in input_parts(messages).items():
            INPUT_CHARS.labels(job_type, part).inc(n)
        turn = sum(m.get("role") == "tool" for m in messages)
        CALLS_BY_TURN.labels(job_type, str(turn) if turn < _MAX_TURN_LABEL else f"{_MAX_TURN_LABEL}+").inc()
        tokens = next((v for v in (getattr(usage, n, None) for n in ("prompt_tokens", "input_tokens")) if isinstance(v, int)), 0)
        if tokens:
            INPUT_TOKENS_PER_CALL.labels(job_type).observe(tokens)
        for details in ("prompt_tokens_details", "input_tokens_details"):
            cached = getattr(getattr(usage, details, None), "cached_tokens", None)
            if isinstance(cached, int) and cached:
                CACHED_TOKENS.labels(job_type).inc(cached)
                break
        written = getattr(usage, "cache_creation_input_tokens", None)
        if isinstance(written, int) and written:
            CACHE_WRITE_TOKENS.labels(job_type).inc(written)
    except Exception:
        log.warning("LLM 입력 지표를 남기지 못했습니다", exc_info=True)
