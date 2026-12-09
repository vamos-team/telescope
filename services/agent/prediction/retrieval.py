"""retrieval 에이전트용 입구(`/mcp`) 클라이언트.

범위(기준 시점·데이터 판·허용 문서·임베딩 모델)는 job-shell이 고정한 `JobContext`에서만 만든다
(`ctx.retrieval_scope_headers()`). LLM이나 payload가 범위를 정하지 않는다. 도구 인자에는 범위가 없다.

파이프라인 함수는 job-shell의 작업 스레드에서 동기로 돈다. MCP 호출은 비동기라서 한 묶음의 호출을
`asyncio.run`으로 한 번에 돌린다(연결 하나에 여러 도구 호출).
"""

import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from opentelemetry.propagate import inject

from job_shell.jobs.pipeline import JobContext

log = logging.getLogger(__name__)

T = TypeVar("T")
DEFAULT_TIMEOUT_SECONDS = 60.0


class RetrievalError(Exception):
    """retrieval이 도구 오류를 돌려줬거나 연결하지 못했다. code는 retrieval 오류 코드(연결 실패면 UNAVAILABLE)."""

    def __init__(self, code: str, message: str, body: dict[str, Any] | None = None) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.body = body or {}


Call = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class RetrievalClient:
    """작업마다 범위 헤더를 붙여 `/mcp`에 연결한다. 주소와 내부 키만 들고 있고 상태는 없다."""

    base_url: str
    api_key: str
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS

    @classmethod
    def from_env(cls) -> "RetrievalClient":
        """RETRIEVAL_SERVICE_BASE_URL(예: http://retrieval:8000)과 공유 내부 키 INTERNAL_API_KEY를 읽는다."""
        base_url = os.environ.get("RETRIEVAL_SERVICE_BASE_URL") or ""
        api_key = os.environ.get("INTERNAL_API_KEY") or ""
        if not base_url or not api_key:
            raise ValueError("질문 생성에는 RETRIEVAL_SERVICE_BASE_URL과 INTERNAL_API_KEY가 필요합니다.")
        timeout = float(os.environ.get("RETRIEVAL_TIMEOUT_SECONDS") or DEFAULT_TIMEOUT_SECONDS)
        return cls(base_url.rstrip("/"), api_key, timeout)

    def headers(self, ctx: JobContext) -> dict[str, str]:
        headers = {"X-Internal-Api-Key": self.api_key, **ctx.retrieval_scope_headers()}
        inject(headers)
        return headers

    def run(self, ctx: JobContext, work: Callable[[Call], Awaitable[T]]) -> T:
        """연결을 하나 열고 work(call)을 돌린다. call(도구 이름, 인자)는 구조화된 응답 dict를 준다."""
        return asyncio.run(self._run(ctx, work))

    async def _run(self, ctx: JobContext, work: Callable[[Call], Awaitable[T]]) -> T:
        from fastmcp import Client
        from fastmcp.client.transports import StreamableHttpTransport

        transport = StreamableHttpTransport(f"{self.base_url}/mcp", headers=self.headers(ctx))
        try:
            async with Client(transport, timeout=self.timeout_seconds) as client:

                async def call(name: str, args: dict[str, Any]) -> dict[str, Any]:
                    result = await client.call_tool(name, args, raise_on_error=False)
                    if result.is_error:
                        raise _tool_error(name, result)
                    if isinstance(result.structured_content, dict):
                        return result.structured_content
                    return json.loads(_text(result))

                return await work(call)
        except RetrievalError:
            raise
        except Exception as e:  # 연결·시간 초과·응답 해석 실패. 원인은 로그에만 남긴다
            log.warning("retrieval 연결 실패(작업 %s): %s", ctx.job_id, type(e).__name__, exc_info=True)
            raise RetrievalError("UNAVAILABLE", "retrieval에 연결하지 못했습니다.") from e


def _text(result: Any) -> str:
    return "".join(getattr(c, "text", "") for c in result.content or [])


def _tool_error(name: str, result: Any) -> RetrievalError:
    """도구 오류 본문은 `{"code", "message", ...}` JSON이다(retrieval api-spec 3.8). 아니면 UNKNOWN."""
    text = _text(result)
    try:
        body = json.loads(text)
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        body = {}
    code = str(body.get("code") or "UNKNOWN")
    return RetrievalError(code, str(body.get("message") or text or name), body)
