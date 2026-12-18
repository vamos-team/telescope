"""작업마다 쓰는 LLM 설정(#988, docs/backend/admin-ai-settings.md, ai-contract 2.22).

research는 관리자 AI 설정이 켜져 있으면 작업 요청에 `llm`(설정 버전·제공자·모델)을 싣는다. 키는 싣지 않는다.
작업 실행기(`JobWorker`)가 작업을 돌리기 전에 그 값을 contextvar에 담고, agent·ingestion-worker의 LLM 연결은
호출할 때 `current()`를 본다. 값이 있으면 그 설정으로, 없으면 지금처럼 각 서버 env(#983)로 돈다.

키는 처음 쓸 때 research 내부 API(`GET /internal/v1/ai-settings/{version}/key`)에서 받아 메모리에만 버전별로 둔다.
받지 못하면 env로 넘어가지 않고 작업을 실패시킨다(관리자가 고른 공급자를 몰래 바꾸지 않는다).

실제로 쓴 제공자·모델은 `note_used`로 모아, 실행기가 결과의 `llm` 칸에 붙인다.

설정 오류(키를 받지 못함, 관리자 설정도 env LLM도 없음)는 `report_config_error`로 작업 단위에 기록한다(#1028).
파이프라인이 LLM 오류를 자기 문구로 바꿔 던져도, 실행기는 작업이 실패하면 이 문구를 먼저 남긴다.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from contextvars import ContextVar, Token
from dataclasses import dataclass
from typing import Any

import httpx

from job_shell.jobs.pipeline import PipelineError

logger = logging.getLogger(__name__)

KEY_PATH = "/internal/v1/ai-settings/{version}/key"
# 키는 설정 버전마다 바뀌지 않는다. 다만 폐기(새 키·끄기)를 너무 늦게 알지 않게 오래 들고 있지 않는다
KEY_TTL_SECONDS = 600.0
KEY_TIMEOUT_SECONDS = 5.0
KEY_NOT_FOUND_MESSAGE = "관리자 AI 설정의 키를 찾지 못했습니다(바뀌었거나 꺼졌습니다). 다시 시도해 주세요."
KEY_UNAVAILABLE_MESSAGE = "관리자 AI 설정의 키를 받지 못했습니다. 잠시 후 다시 시도해 주세요."


class LlmKeyError(PipelineError):
    """관리자 AI 설정의 키를 받지 못했다. 사용자에게 보여도 되는 문구로 작업을 실패시킨다."""


@dataclass(frozen=True)
class JobLlm:
    """작업 하나의 LLM 설정. 키는 `api_key()`로 처음 쓸 때 받는다."""

    setting_version: int
    provider: str
    model: str

    def api_key(self) -> str:
        """이 설정 버전의 API 키. 메모리 캐시에 없으면 research에서 받는다."""
        try:
            return _key_client().get(self.setting_version)
        except LlmKeyError as e:
            report_config_error(e.user_message)
            raise


_CURRENT: ContextVar[JobLlm | None] = ContextVar("job_llm", default=None)
_USED: ContextVar[list[tuple[str, str]] | None] = ContextVar("job_llm_used", default=None)
# 작업 중 생긴 설정 오류 문구. 목록 객체라 파이프라인 스레드(copy_context)에서 넣어도 실행기가 본다
_CONFIG_ERRORS: ContextVar[list[str] | None] = ContextVar("job_llm_config_errors", default=None)


def current() -> JobLlm | None:
    """지금 작업의 관리자 AI 설정. 없으면 None(env로 돈다)."""
    return _CURRENT.get()


def from_payload(payload: dict[str, Any]) -> JobLlm | None:
    """작업 payload의 `llm` 칸을 읽는다. 없으면 None. 모양이 틀리면 ValueError(요청 검증을 지난 값이라 생기지 않아야 한다)."""
    raw = payload.get("llm") if isinstance(payload, dict) else None
    if not raw:
        return None
    return JobLlm(setting_version=int(raw["setting_version"]), provider=str(raw["provider"]), model=str(raw["model"]))


def begin(payload: dict[str, Any]) -> tuple[Token, Token, Token]:
    """작업을 돌리기 전에 부른다. 설정과 '쓴 모델'·'설정 오류' 목록을 이 작업의 contextvar에 담는다."""
    return _CURRENT.set(from_payload(payload)), _USED.set([]), _CONFIG_ERRORS.set([])


def end(tokens: tuple[Token, Token, Token]) -> None:
    """`begin`으로 담은 값을 되돌린다."""
    current_token, used_token, errors_token = tokens
    _CURRENT.reset(current_token)
    _USED.reset(used_token)
    _CONFIG_ERRORS.reset(errors_token)


def report_config_error(message: str) -> None:
    """LLM 설정 오류(키를 받지 못함, 설정 없음)를 이 작업에 기록한다(#1028). 작업 밖이면 아무것도 하지 않는다.

    파이프라인이 오류를 잡아 자기 문구로 바꿔도, 작업이 실패하면 실행기가 이 문구를 먼저 쓴다.
    """
    errors = _CONFIG_ERRORS.get()
    if errors is None:
        return
    with _USED_LOCK:
        if message not in errors:
            errors.append(message)


def config_error() -> str | None:
    """이 작업에서 처음 기록된 설정 오류 문구. 없으면 None."""
    errors = _CONFIG_ERRORS.get()
    with _USED_LOCK:
        return errors[0] if errors else None


def note_used(provider: str, model: str) -> None:
    """LLM 연결이 호출할 때마다 부른다. 같은 (제공자, 모델)은 한 번만 남는다. 작업 밖(로컬 도구 등)이면 아무것도 하지 않는다.

    목록 객체는 파이프라인이 만든 스레드에도 같이 이어지므로(contextvars 복사는 같은 객체를 가리킨다) 잠금으로 보호한다.
    """
    used = _USED.get()
    if used is None:
        return
    with _USED_LOCK:
        if (provider, model) not in used:
            used.append((provider, model))


_USED_LOCK = threading.Lock()


def annotate(result: Any) -> Any:
    """결과(dict)에 이 작업이 실제로 쓴 LLM을 `llm` 칸으로 붙인다. LLM을 쓰지 않았거나 dict가 아니면 그대로 둔다.

    `{"settingVersion": 12 | None, "used": [{"provider": "anthropic", "model": "..."}]}`.
    settingVersion이 None이면 관리자 설정 없이 env로 돈 것이다.
    """
    used = _USED.get()
    if not isinstance(result, dict) or not used or "llm" in result:
        return result
    job = _CURRENT.get()
    return {**result, "llm": {"settingVersion": job.setting_version if job else None,
                              "used": [{"provider": p, "model": m} for p, m in used]}}


class KeyClient:
    """research 키 조회 내부 API 클라이언트. 받은 키는 버전별로 메모리에만 잠깐 둔다(저장·로그 없음)."""

    def __init__(self, base_url: str | None, internal_api_key: str | None, *, ttl: float = KEY_TTL_SECONDS,
                 timeout: float = KEY_TIMEOUT_SECONDS, transport: httpx.BaseTransport | None = None) -> None:
        self._base = (base_url or "").rstrip("/")
        self._internal_key = internal_api_key or ""
        self._ttl = ttl
        self._timeout = timeout
        self._transport = transport
        self._cache: dict[int, tuple[str, float]] = {}
        self._lock = threading.Lock()

    def get(self, version: int) -> str:
        """버전의 키. 캐시에 있으면 그것을, 없으면 research에서 받는다.

        Raises:
            LlmKeyError: 주소·내부 키가 없거나, research가 404(없는 버전·꺼짐·폐기)·오류로 답했을 때
        """
        now = time.monotonic()
        with self._lock:
            cached = self._cache.get(version)
            if cached and now - cached[1] < self._ttl:
                return cached[0]
        key = self._fetch(version)
        with self._lock:
            self._cache[version] = (key, now)
        return key

    def _fetch(self, version: int) -> str:
        if not self._base or not self._internal_key:
            logger.error("관리자 AI 설정 키를 받을 research 주소(RESEARCH_SERVICE_BASE_URL)나 내부 키가 없다: version=%s", version)
            raise LlmKeyError(KEY_UNAVAILABLE_MESSAGE)
        try:
            with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                resp = client.get(self._base + KEY_PATH.format(version=version),
                                  headers={"X-Internal-Api-Key": self._internal_key})
        except httpx.HTTPError as e:
            logger.warning("관리자 AI 설정 키 조회 실패: version=%s, reason=%s", version, type(e).__name__)
            raise LlmKeyError(KEY_UNAVAILABLE_MESSAGE) from None
        if resp.status_code == 404:
            logger.warning("관리자 AI 설정 키가 없다(폐기·꺼짐): version=%s", version)
            raise LlmKeyError(KEY_NOT_FOUND_MESSAGE)
        if resp.status_code != 200:
            logger.warning("관리자 AI 설정 키 조회 실패: version=%s, status=%s", version, resp.status_code)
            raise LlmKeyError(KEY_UNAVAILABLE_MESSAGE)
        try:
            key = resp.json()["data"]["apiKey"]
        except (ValueError, KeyError, TypeError):
            logger.warning("관리자 AI 설정 키 응답 형식이 다르다: version=%s", version)
            raise LlmKeyError(KEY_UNAVAILABLE_MESSAGE) from None
        if not isinstance(key, str) or not key:
            raise LlmKeyError(KEY_UNAVAILABLE_MESSAGE)
        logger.info("관리자 AI 설정 키를 받았다: version=%s", version)
        return key


_client: KeyClient | None = None
_client_lock = threading.Lock()


def _key_client() -> KeyClient:
    """환경변수(RESEARCH_SERVICE_BASE_URL, INTERNAL_API_KEY)로 만든 공용 클라이언트. 처음 쓸 때 만든다."""
    global _client
    with _client_lock:
        if _client is None:
            _client = KeyClient(os.environ.get("RESEARCH_SERVICE_BASE_URL"), os.environ.get("INTERNAL_API_KEY"))
        return _client


def set_key_client(client: KeyClient | None) -> None:
    """공용 클라이언트를 바꾼다(시험용). None이면 다음에 환경변수로 다시 만든다."""
    global _client
    with _client_lock:
        _client = client
