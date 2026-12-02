"""조회 오류. 응답은 { code, message, ...extra } 한 모양이다(main의 처리기가 바꾼다).
부르는 쪽(research·agent)은 HTTP 상태보다 code로 갈래를 나눈다."""
from __future__ import annotations

from typing import Any


class RetrievalError(Exception):
    status_code = 400
    code = "BAD_REQUEST"

    def __init__(self, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.message = message
        self.extra = extra

    def body(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, **self.extra}


class InvalidDataVersion(RetrievalError):
    """dataVersion 모양이 틀렸거나 허용 위치 밖이다. 다른 판으로 대신 열지 않는다."""
    status_code = 422
    code = "INVALID_DATA_VERSION"


class DataVersionNotFound(RetrievalError):
    """알려 준 판의 파일이 저장소에 없다."""
    status_code = 422
    code = "DATA_VERSION_NOT_FOUND"


class TableNotFound(RetrievalError):
    status_code = 404
    code = "TABLE_NOT_FOUND"


class TableGone(RetrievalError):
    """정정공시로 이 tableId의 공시가 적재본에서 빠졌다. supersededBy로 새 표를 알려 준다."""
    status_code = 410
    code = "TABLE_GONE"


class InvalidQuery(RetrievalError):
    status_code = 422
    code = "INVALID_QUERY"


class InvalidScope(RetrievalError):
    """X-Scope-* 헤더가 없거나 틀렸다."""
    status_code = 422
    code = "INVALID_SCOPE"
