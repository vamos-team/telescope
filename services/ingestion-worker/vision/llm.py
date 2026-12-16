"""ingestion-worker의 LLM 공급자 고르기(#983). VLM 처리기·적재 보정(loaders/repair)·공시 요약(loaders/summaries)이 함께 쓴다.

agent와 같은 `LLM_PROVIDER`(openai 기본 | anthropic)를 읽는다. 여기서는 키가 없으면 LLM 기능만 끄고(None) 나머지 적재는
그대로 한다. 지금까지 `OPENAI_API_KEY`가 없을 때와 같은 동작이다.

- openai: 키 `OPENAI_API_KEY`, 모델은 `INGEST_LLM_MODEL`, 비면 기존 기본 모델(`DEFAULT_MODEL`). Responses API로 부른다
- anthropic: 키 `ANTHROPIC_API_KEY`, 모델은 `INGEST_LLM_MODEL`이 꼭 있어야 한다(기본 모델을 코드에 두지 않는다). Messages API

`Caller`는 프롬프트 하나(+그림 한 장)를 보내 글 답을 받는다. 스키마를 주면 JSON 구조화 출력으로 받는다.
로그와 예외 문구에는 API 키와 문서 내용을 남기지 않는다.
"""
from __future__ import annotations

import base64
import os
from dataclasses import dataclass
from typing import Any, Callable, Optional

OPENAI = "openai"
ANTHROPIC = "anthropic"
PROVIDERS = (OPENAI, ANTHROPIC)
KEY_ENV = {OPENAI: "OPENAI_API_KEY", ANTHROPIC: "ANTHROPIC_API_KEY"}
MODEL_ENV = "INGEST_LLM_MODEL"
# #65 측정: 차트 12개 정답 76/76, 지어낸 숫자 0, 숫자와 칸의 짝 12/12, 설명 6/6
DEFAULT_MODEL = "gpt-6.1-terra"
# Claude는 thinking이 출력 상한(max_tokens)을 함께 쓴다(Opus 5.5는 끌 수 없다). 작업별 상한이 작아도 답이 잘리지 않게 바닥을 둔다
CLAUDE_MIN_MAX_TOKENS = 16000

Getter = Callable[[str], str]


def _environ(name: str) -> str:
    return os.environ.get(name, "")


@dataclass(frozen=True)
class Settings:
    provider: str
    api_key: str
    model: str


def _job_settings() -> Optional[Settings]:
    """지금 작업에 관리자 AI 설정이 실렸으면 그 설정(#988). 키는 job-shell이 research에서 받는다(못 받으면 작업 실패).

    job-shell 밖(명령줄 적재 도구 등)에서는 None이다.
    """
    try:
        from job_shell import llm as job_llm
    except ImportError:
        return None
    job = job_llm.current()
    if job is None:
        return None
    return Settings(job.provider, job.api_key(), job.model)


def note_used(provider: str, model: str) -> None:
    """실제로 부른 제공자·모델을 job-shell에 알린다. 실행기가 결과의 `llm` 칸에 남긴다(#988). job-shell 밖이면 아무것도 하지 않는다."""
    try:
        from job_shell import llm as job_llm
    except ImportError:
        return
    job_llm.note_used(provider, model)


def settings(get: Getter = _environ) -> Optional[Settings]:
    """공급자·키·모델을 읽는다. 작업에 관리자 AI 설정이 실렸으면 그것을 먼저 쓰고(#988), 없으면 env를 읽는다.

    env 키가 없으면 None(LLM 기능을 끈다). LLM_PROVIDER가 정해진 값이 아니거나, anthropic인데 INGEST_LLM_MODEL이 없으면
    ValueError로 멈춘다(잘못된 설정을 조용히 끄거나 다른 공급자로 넘기지 않는다). 관리자 설정의 키를 받지 못하면 env로 넘어가지 않고
    job-shell의 LlmKeyError가 그대로 올라간다.
    """
    job = _job_settings()
    if job is not None:
        return job
    provider = (get("LLM_PROVIDER") or OPENAI).strip().lower()
    if provider not in PROVIDERS:
        raise ValueError(f"LLM_PROVIDER는 {' 또는 '.join(PROVIDERS)}여야 합니다: {provider!r}")
    key = (get(KEY_ENV[provider]) or "").strip()
    if not key:
        return None
    model = (get(MODEL_ENV) or "").strip()
    if not model:
        if provider != OPENAI:
            raise ValueError(f"LLM_PROVIDER={ANTHROPIC}이면 {MODEL_ENV}에 모델을 적어야 합니다.")
        model = DEFAULT_MODEL
    return Settings(provider, key, model)


class IncompleteAnswer(RuntimeError):
    """답이 끝나지 않았다(출력 상한·거절 등). 구조화 출력이어도 JSON이 잘릴 수 있어 읽지 않는다.

    다시 시도할 수 있는 실패다. ValueError가 아니라서 공시 요약은 영구 실패로 저장하지 않고(`summaries._repeats`),
    적재 보정은 시도 횟수 안에서 다시 묻는다(#983 리뷰).
    """


@dataclass(frozen=True)
class Answer:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    complete: bool = True
    reason: str = ""  # complete가 아닐 때 끝난 이유(공급자 표기 그대로)

    def complete_text(self) -> str:
        """끝난 답의 글. 끝나지 않았으면 IncompleteAnswer."""
        if not self.complete:
            raise IncompleteAnswer(self.reason or "incomplete")
        return self.text


def make_client(s: Settings, *, timeout: float, max_retries: int) -> Any:
    """공급자의 SDK 클라이언트를 만든다. 요청 한도(429)·연결 오류·5xx는 SDK가 max_retries만큼 다시 시도한다."""
    if s.provider == ANTHROPIC:
        from anthropic import Anthropic
        return Anthropic(api_key=s.api_key, timeout=timeout, max_retries=max_retries)
    from openai import OpenAI
    return OpenAI(api_key=s.api_key, timeout=timeout, max_retries=max_retries)


def openai_request(model: str, prompt: str, image_png: Optional[bytes], schema: Optional[dict], name: str,
                   max_output_tokens: int) -> dict:
    """OpenAI Responses API 요청 본문. 상태를 서버에 남기지 않는다(store=False)."""
    content: list[dict] = [{"type": "input_text", "text": prompt}]
    if image_png:
        content.append({"type": "input_image", "detail": "high",
                        "image_url": "data:image/png;base64," + base64.b64encode(image_png).decode("ascii")})
    body: dict = {"model": model, "store": False, "input": [{"role": "user", "content": content}],
                  "max_output_tokens": max_output_tokens}
    if schema is not None:
        body["text"] = {"format": {"type": "json_schema", "name": name, "strict": True, "schema": schema}}
    return body


def claude_request(model: str, prompt: str, image_png: Optional[bytes], schema: Optional[dict],
                   max_output_tokens: int) -> dict:
    """Claude Messages API 요청 본문. 그림을 글보다 앞에 둔다. 스키마는 SDK의 transform_schema로 Claude가 받는 모양으로 맞춘다."""
    content: list[dict] = []
    if image_png:
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                    "data": base64.standard_b64encode(image_png).decode("ascii")}})
    content.append({"type": "text", "text": prompt})
    body: dict = {"model": model, "max_tokens": max(max_output_tokens, CLAUDE_MIN_MAX_TOKENS),
                  "messages": [{"role": "user", "content": content}]}
    if schema is not None:
        from anthropic import transform_schema
        body["output_config"] = {"format": {"type": "json_schema", "schema": transform_schema(schema)}}
    return body


class Caller:
    """프롬프트 하나(+PNG 한 장)를 보내 Answer를 받는다. 공급자에 따라 요청·응답 모양만 다르다."""

    def __init__(self, s: Settings, *, timeout: float, max_retries: int, client: Any = None):
        self.provider, self.model = s.provider, s.model
        self.client = client if client is not None else make_client(s, timeout=timeout, max_retries=max_retries)

    def __call__(self, prompt: str, *, image_png: Optional[bytes] = None, schema: Optional[dict] = None,
                 name: str = "output", max_output_tokens: int) -> Answer:
        note_used(self.provider, self.model)
        if self.provider == ANTHROPIC:
            resp = self.client.messages.create(**claude_request(self.model, prompt, image_png, schema, max_output_tokens))
            u = getattr(resp, "usage", None)
            tin = sum(getattr(u, n, 0) or 0 for n in ("input_tokens", "cache_read_input_tokens",
                                                       "cache_creation_input_tokens"))
            text = "".join(getattr(b, "text", "") or "" for b in resp.content or [] if b.type == "text")
            stop = getattr(resp, "stop_reason", "") or ""
            return Answer(text, tin, getattr(u, "output_tokens", 0) or 0,
                          complete=stop in ("end_turn", "stop_sequence"), reason=stop)
        resp = self.client.responses.create(**openai_request(self.model, prompt, image_png, schema, name,
                                                             max_output_tokens))
        u = getattr(resp, "usage", None)
        status = getattr(resp, "status", "completed")
        reason = getattr(getattr(resp, "incomplete_details", None), "reason", "") or ""
        return Answer(resp.output_text or "", getattr(u, "input_tokens", 0) or 0, getattr(u, "output_tokens", 0) or 0,
                      complete=status == "completed", reason=f"{status} {reason}".strip())


def fingerprint_model(s: Optional[Settings]) -> str:
    """적재 지문에 넣을 모델 표기. 공급자를 바꾸면 결과를 다시 만들게 한다. openai는 기존 지문과 같게 모델 이름만 쓴다."""
    if s is None:
        return ""
    return s.model if s.provider == OPENAI else f"{s.provider}:{s.model}"
