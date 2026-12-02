import json

from fastmcp.exceptions import ToolError, ValidationError
from fastmcp.server.middleware import Middleware
from pydantic import ValidationError as PydanticValidationError

from errors import InvalidQuery, RetrievalError


class RetrievalErrors(Middleware):
    """조회 오류를 화면용과 같은 {code, message, ...} 본문의 도구 오류로 바꾼다. LLM이 인자를 고쳐 다시 부를 수 있다."""

    async def on_call_tool(self, context, call_next):
        try:
            return await call_next(context)
        except ValidationError as e:
            raise ToolError(json.dumps(_invalid_arguments(e).body(), ensure_ascii=False)) from e
        except Exception as e:
            cause = _retrieval_error(e)
            if cause is None:
                raise
            raise ToolError(json.dumps(cause.body(), ensure_ascii=False)) from cause


def _retrieval_error(e: BaseException | None) -> RetrievalError | None:
    """도구·의존성 실패는 FastMCP가 한두 겹 감싸므로 원인 사슬을 따라간다."""
    while e is not None and not isinstance(e, RetrievalError):
        e = e.__cause__
    return e


def _invalid_arguments(e: ValidationError) -> InvalidQuery:
    """도구 인자 검증 실패. 입력값은 싣지 않고 칸 이름과 규칙만 알린다."""
    cause = e.__cause__
    if not isinstance(cause, PydanticValidationError):
        return InvalidQuery("도구 인자가 형식에 맞지 않습니다.")
    errors = [
        {"field": ".".join(str(x) for x in d["loc"]), "type": d["type"], "message": d["msg"]}
        for d in cause.errors(include_url=False, include_context=False, include_input=False)
    ]
    return InvalidQuery("도구 인자가 형식에 맞지 않습니다.", errors=errors)
