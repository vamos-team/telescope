"""LLM 공급자 고르기(#983).

`LLM_PROVIDER`(openai 기본 | anthropic) 하나로 모든 에이전트의 공급자를 한 번에 바꾼다. 기능별로 섞어 쓰지 않는다.
등록 함수는 여기서 클라이언트와 모델을 받아 `json_llm`·`tool_llm`으로 LLM 함수를 만든다. 함수 모양은 공급자와 상관없이 같다.

- openai: 키는 `OPENAI_API_KEY`. 모델 env가 비면 각 기능의 기존 기본 모델을 쓴다(지금 배포를 그대로 두려고)
- anthropic: 키는 `ANTHROPIC_API_KEY`. 기본 모델을 코드에 두지 않으므로 기능별 모델 env가 꼭 있어야 한다

키와 모델이 없으면 등록할 때 ValueError로 멈춘다(가짜 결과나 다른 공급자로 넘어가지 않는다).
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

OPENAI = "openai"
ANTHROPIC = "anthropic"
PROVIDERS = (OPENAI, ANTHROPIC)
KEY_ENV = {OPENAI: "OPENAI_API_KEY", ANTHROPIC: "ANTHROPIC_API_KEY"}

OnCall = Callable[[str, float, object | None], None]


def provider() -> str:
    """`LLM_PROVIDER`를 읽는다. 비면 openai. 정해진 값이 아니면 ValueError(오타로 다른 공급자가 쓰이지 않게)."""
    name = (os.environ.get("LLM_PROVIDER") or OPENAI).strip().lower()
    if name not in PROVIDERS:
        raise ValueError(f"LLM_PROVIDER는 {' 또는 '.join(PROVIDERS)}여야 합니다: {name!r}")
    return name


def key_env() -> str:
    """지금 공급자의 API 키 환경변수 이름. 오류 문구와 키 확인에 쓴다."""
    return KEY_ENV[provider()]


def require_key(purpose: str) -> str:
    """지금 공급자의 키를 돌려준다. 없으면 '<purpose>에는 <키 이름>이 필요합니다.'로 ValueError."""
    name = key_env()
    value = (os.environ.get(name) or "").strip()
    if not value:
        raise ValueError(f"{purpose}에는 {name}가 필요합니다.")
    return value


def model(*names: str, openai_default: str) -> str:
    """앞에 적은 env부터 처음 값이 있는 것을 모델로 쓴다.

    모두 비면 openai는 `openai_default`(기능별 기존 기본값)를 쓰고, anthropic은 ValueError로 멈춘다.
    Claude 기본 모델을 코드에 박지 않는 이유는 #983·#986 결정(관리자 설정 > env > 없으면 거절)을 따르기 때문이다.
    """
    for name in names:
        value = (os.environ.get(name) or "").strip()
        if value:
            return value
    if provider() == OPENAI:
        return openai_default
    raise ValueError(f"LLM_PROVIDER={ANTHROPIC}이면 {' 또는 '.join(names)}에 모델을 적어야 합니다.")


@dataclass(frozen=True)
class Provider:
    """공급자 하나의 클라이언트. 같은 클라이언트로 JSON 호출과 도구 호출 함수를 함께 만들 수 있다."""

    name: str
    client: Any

    def json_llm(self, model_name: str, on_call: OnCall | None = None) -> Any:
        """`(messages, JSON 스키마) → 파싱한 JSON` 함수(questions.LLM·analysis.llm.LLM 모양)를 만든다."""
        if self.name == ANTHROPIC:
            from llm_provider.claude import make_claude_llm

            return make_claude_llm(self.client, model_name, on_call)
        import prediction.llm as openai_llm  # 시험이 make_openai_llm을 바꿔 끼울 수 있게 호출할 때 찾는다

        if on_call is None:
            return openai_llm.make_openai_llm(self.client, model_name)
        return openai_llm.make_openai_llm(self.client, model_name, on_call=on_call)

    def tool_llm(self, model_name: str, on_call: OnCall | None = None) -> Any:
        """`(messages, 도구 정의, tool_choice) → Reply` 함수(card_plan.llm.ToolLLM 모양)를 만든다."""
        if self.name == ANTHROPIC:
            from llm_provider.claude import make_claude_tool_llm

            return make_claude_tool_llm(self.client, model_name, on_call)
        from card_plan.llm import make_openai_tool_llm

        return make_openai_tool_llm(self.client, model_name, on_call=on_call)


def from_env(purpose: str, timeout: float) -> Provider:
    """키를 확인하고 클라이언트를 만든다. 연결 오류·시간 초과·429·5xx는 클라이언트가 한 번 더 시도한다(max_retries=1)."""
    name = provider()
    key = require_key(purpose)
    if name == ANTHROPIC:
        from anthropic import Anthropic

        return Provider(name, Anthropic(api_key=key, timeout=timeout, max_retries=1))
    from openai import OpenAI

    return Provider(name, OpenAI(api_key=key, timeout=timeout, max_retries=1))
