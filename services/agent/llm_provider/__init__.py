"""LLM 공급자 고르기(#983, #988).

두 곳에서 공급자가 정해진다.
1. **작업의 관리자 AI 설정(#988)**: research가 관리자 설정이 켜져 있으면 작업 요청에 `llm`(설정 버전·제공자·모델)을 싣고,
   job-shell 실행기가 그 값을 contextvar에 담는다(`job_shell.llm.current()`). LLM 함수는 호출할 때 이 값을 먼저 보고,
   있으면 그 제공자·모델과 research에서 받은 키로 부른다.
2. **env(#983)**: 작업에 설정이 없으면 `LLM_PROVIDER`(openai 기본 | anthropic)와 그 키·기능별 모델 env로 부른다.

등록 함수는 여기서 `json_llm`·`tool_llm`으로 LLM 함수를 만든다. 함수 모양은 공급자와 상관없이 같다.

- openai: 키는 `OPENAI_API_KEY`. 모델 env가 비면 각 기능의 기존 기본 모델을 쓴다
- anthropic: 키는 `ANTHROPIC_API_KEY`. 기본 모델을 코드에 두지 않는다

키나 모델 env가 없어도 서버는 뜬다(관리자 설정이 실린 작업은 돌 수 있어야 하므로). 작업에 관리자 설정도 env도 없으면
그 작업만 사용자에게 보여도 되는 문구로 실패한다. `LLM_PROVIDER` 값이 틀리면 기동을 멈춘다(오타로 다른 공급자가 쓰이지 않게).
"""

from __future__ import annotations

import logging
import os
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from job_shell import llm as job_llm
from job_shell.jobs.pipeline import PipelineError

log = logging.getLogger(__name__)

OPENAI = "openai"
ANTHROPIC = "anthropic"
PROVIDERS = (OPENAI, ANTHROPIC)
KEY_ENV = {OPENAI: "OPENAI_API_KEY", ANTHROPIC: "ANTHROPIC_API_KEY"}
NO_LLM_MESSAGE = "AI 설정이 없어 실행할 수 없습니다. 관리자에게 AI 설정을 요청해 주세요."
DEFAULT_TIMEOUT_SECONDS = 60.0
TEST_TIMEOUT_SECONDS = 20.0
_SECRET = re.compile(r"sk-[A-Za-z0-9_\-]{4,}")

OnCall = Callable[[str, float, object | None], None]


def provider() -> str:
    """`LLM_PROVIDER`를 읽는다. 비면 openai. 정해진 값이 아니면 ValueError(오타로 다른 공급자가 쓰이지 않게)."""
    name = (os.environ.get("LLM_PROVIDER") or OPENAI).strip().lower()
    if name not in PROVIDERS:
        raise ValueError(f"LLM_PROVIDER는 {' 또는 '.join(PROVIDERS)}여야 합니다: {name!r}")
    return name


def key_env() -> str:
    """지금 env 공급자의 API 키 환경변수 이름. 오류 문구와 키 확인에 쓴다."""
    return KEY_ENV[provider()]


def require_key(purpose: str) -> str:
    """지금 env 공급자의 키를 돌려준다. 없으면 '<purpose>에는 <키 이름>이 필요합니다.'로 ValueError. 로컬 평가 도구가 쓴다."""
    name = key_env()
    value = (os.environ.get(name) or "").strip()
    if not value:
        raise ValueError(f"{purpose}에는 {name}가 필요합니다.")
    return value


def model(*names: str, openai_default: str) -> str | None:
    """앞에 적은 env부터 처음 값이 있는 것을 env 모델로 쓴다.

    모두 비면 openai는 `openai_default`(기능별 기존 기본값)를 쓰고, anthropic은 None이다(코드에 Claude 기본 모델을 두지 않는다,
    #986 D6). None이면 그 기능은 관리자 설정이 실린 작업만 돌 수 있다.
    """
    for name in names:
        value = (os.environ.get(name) or "").strip()
        if value:
            return value
    if provider() == OPENAI:
        return openai_default
    log.warning("LLM_PROVIDER=%s인데 %s에 모델이 없습니다. 관리자 AI 설정이 실린 작업만 실행합니다.", ANTHROPIC, " 또는 ".join(names))
    return None


def make_client(name: str, api_key: str, timeout: float, max_retries: int = 1) -> Any:
    """공급자의 SDK 클라이언트를 만든다. 연결 오류·시간 초과·429·5xx는 클라이언트가 max_retries만큼 다시 시도한다."""
    if name == ANTHROPIC:
        from anthropic import Anthropic

        return Anthropic(api_key=api_key, timeout=timeout, max_retries=max_retries)
    from openai import OpenAI

    return OpenAI(api_key=api_key, timeout=timeout, max_retries=max_retries)


def _adapter(name: str, client: Any, model_name: str, on_call: OnCall | None, kind: str) -> Any:
    """공급자·종류(JSON·도구 호출)에 맞는 LLM 함수 하나를 만든다."""
    if name == ANTHROPIC:
        from llm_provider.claude import make_claude_llm, make_claude_tool_llm

        return (make_claude_llm if kind == "json" else make_claude_tool_llm)(client, model_name, on_call)
    if kind == "json":
        import prediction.llm as openai_llm  # 시험이 make_openai_llm을 바꿔 끼울 수 있게 호출할 때 찾는다

        if on_call is None:
            return openai_llm.make_openai_llm(client, model_name)
        return openai_llm.make_openai_llm(client, model_name, on_call=on_call)
    from card_plan.llm import make_openai_tool_llm

    return make_openai_tool_llm(client, model_name, on_call=on_call)


# 관리자 설정 버전별 클라이언트. 같은 버전의 작업은 클라이언트(연결)를 다시 쓴다. 키는 이 객체 안 메모리에만 있다
_JOB_CLIENTS: dict[tuple[int, str, float], Any] = {}
_JOB_CLIENTS_LOCK = threading.Lock()


def _job_client(job: job_llm.JobLlm, timeout: float) -> Any:
    """작업의 관리자 설정으로 클라이언트를 만들거나 다시 쓴다. 키는 job-shell이 research에서 받는다(못 받으면 작업 실패)."""
    cache_key = (job.setting_version, job.provider, timeout)
    with _JOB_CLIENTS_LOCK:
        client = _JOB_CLIENTS.get(cache_key)
    if client is None:
        client = make_client(job.provider, job.api_key(), timeout)
        with _JOB_CLIENTS_LOCK:
            _JOB_CLIENTS.setdefault(cache_key, client)
    return client


@dataclass
class Provider:
    """env 공급자와 그 클라이언트. 키가 없으면 client는 None이고, 관리자 설정이 실린 작업만 돌 수 있다."""

    name: str
    client: Any
    timeout: float = DEFAULT_TIMEOUT_SECONDS
    _adapters: dict[tuple[Any, ...], Any] = field(default_factory=dict, repr=False)

    def json_llm(self, model_name: str | None, on_call: OnCall | None = None) -> Any:
        """`(messages, JSON 스키마) → 파싱한 JSON` 함수(questions.LLM·analysis.llm.LLM 모양)."""
        return self._switching(model_name, on_call, "json")

    def tool_llm(self, model_name: str | None, on_call: OnCall | None = None) -> Any:
        """`(messages, 도구 정의, tool_choice) → Reply` 함수(card_plan.llm.ToolLLM 모양)."""
        return self._switching(model_name, on_call, "tool")

    def _switching(self, env_model: str | None, on_call: OnCall | None, kind: str) -> Any:
        """호출할 때 작업의 관리자 설정을 보고 공급자를 고르는 LLM 함수를 만든다. env 연결은 지금 만들어 둔다."""
        env_fn = (_adapter(self.name, self.client, env_model, on_call, kind)
                  if self.client is not None and env_model else None)
        lock = threading.Lock()
        job_fns: dict[tuple[int, str, str], Any] = {}

        def call(*args: Any, **kwargs: Any) -> Any:
            job = job_llm.current()
            if job is not None:
                cache_key = (job.setting_version, job.provider, job.model)
                with lock:
                    fn = job_fns.get(cache_key)
                if fn is None:
                    fn = _adapter(job.provider, _job_client(job, self.timeout), job.model, on_call, kind)
                    with lock:
                        job_fns.setdefault(cache_key, fn)
                job_llm.note_used(job.provider, job.model)
                return fn(*args, **kwargs)
            if env_fn is None:
                log.warning("작업에 관리자 AI 설정이 없고 env(%s, 모델 %s)도 준비되지 않아 실패합니다", self.name, env_model)
                job_llm.report_config_error(NO_LLM_MESSAGE)   # 파이프라인이 문구를 바꿔도 이 문구가 남게(#1028)
                raise PipelineError(NO_LLM_MESSAGE)
            job_llm.note_used(self.name, env_model)
            return env_fn(*args, **kwargs)

        call.model = env_model
        return call


def from_env(purpose: str, timeout: float) -> Provider:
    """env 공급자로 Provider를 만든다. 키가 없으면 경고만 남기고 client 없이 만든다(관리자 설정이 실린 작업은 돈다)."""
    name = provider()
    key = (os.environ.get(KEY_ENV[name]) or "").strip()
    if not key:
        log.warning("%s: %s가 없어 env LLM 없이 뜹니다. 관리자 AI 설정이 실린 작업만 실행합니다.", purpose, KEY_ENV[name])
        return Provider(name, None, timeout)
    return Provider(name, make_client(name, key, timeout), timeout)


def test_connection(provider_name: str, model_name: str, api_key: str) -> tuple[bool, str | None]:
    """관리자 화면의 "연결 확인"(#988). 짧은 호출을 한 번 해 보고 (성공 여부, 실패 사유)를 돌려준다. 키는 남기지 않는다.

    thinking·추론 모델은 출력 상한(16토큰)에 걸려 답이 잘려도 호출은 성공(200)이므로 성공으로 본다.
    """
    try:
        client = make_client(provider_name, api_key, TEST_TIMEOUT_SECONDS, max_retries=0)
        if provider_name == ANTHROPIC:
            client.messages.create(model=model_name, max_tokens=16, messages=[{"role": "user", "content": "ping"}])
        else:
            client.responses.create(model=model_name, input="ping", max_output_tokens=16, store=False)
    except Exception as e:  # SDK 오류 종류가 많다. 사유만 다듬어 돌려준다
        return False, error_message(e)
    return True, None


def error_message(e: Exception) -> str:
    """SDK 오류를 화면에 보여도 되는 한 줄로 바꾼다. API 오류 본문의 종류·메시지만 쓰고 `sk-…` 모양은 가린다."""
    body = getattr(e, "body", None)
    err = body.get("error", body) if isinstance(body, dict) else None
    if isinstance(err, dict) and (err.get("message") or err.get("type")):
        text = f"{err.get('type') or ''}: {err.get('message') or ''}".strip(": ")
    else:
        status = getattr(e, "status_code", None)
        text = f"{type(e).__name__}" + (f" (HTTP {status})" if status else "")
    return _SECRET.sub("sk-***", text)[:300]
