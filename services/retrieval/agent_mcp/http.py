import asyncio
import json

from auth import key_matches

_UNAUTHORIZED = json.dumps(
    {"code": "UNAUTHORIZED", "message": "인증에 실패했습니다."}, ensure_ascii=False
).encode()


class Guard:
    """/mcp 앞단(ASGI): 내부 API 키 확인과 동시 처리 상한. 설정은 앱 lifespan 상태(scope["state"])에서 읽는다."""

    def __init__(self, app) -> None:
        self.app = app
        self.slots: asyncio.Semaphore | None = None

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        settings = scope["state"]["settings"]
        if not key_matches(
            dict(scope["headers"]).get(b"x-internal-api-key"), settings.internal_api_key
        ):
            await send(
                {
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(_UNAUTHORIZED)).encode()),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": _UNAUTHORIZED})
            return
        if self.slots is None:
            self.slots = asyncio.Semaphore(settings.mcp_max_concurrency)
        async with self.slots:
            await self.app(scope, receive, send)
