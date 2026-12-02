import secrets

from fastapi import Header, HTTPException, Request, status


def key_matches(given: str | bytes | None, expected: str) -> bool:
    if not given:
        return False
    given = given.encode() if isinstance(given, str) else given
    return secrets.compare_digest(given, expected.encode())


def verify_internal_api_key(request: Request, x_internal_api_key: str | None = Header(default=None)) -> None:
    if not key_matches(x_internal_api_key, request.state.settings.internal_api_key):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="인증에 실패했습니다.")
