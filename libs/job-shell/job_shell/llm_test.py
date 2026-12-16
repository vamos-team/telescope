"""LLM 연결 확인 내부 경로(#988, ai-contract 2.22). 관리자 AI 설정 화면의 "연결 확인"을 research가 대신 부른다.

작업 큐를 거치지 않는 동기 호출이다. 실제 호출은 agent의 공급자 모듈(`llm_provider.test_connection`, ai 담당)이 하고,
이 모듈은 그 함수를 실행할 때 불러 부르는 연결만 한다(뉴스 실시간 검색과 같은 방식). 공급자 모듈이 없는 서버(ingestion-worker)는
`501`로 답한다. 키는 요청 본문으로만 받고 저장·로그에 남기지 않는다.
"""

from __future__ import annotations

import logging
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from job_shell.auth import verify_internal_api_key

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/internal/v1/llm", dependencies=[Depends(verify_internal_api_key)])

NOT_SUPPORTED_MESSAGE = "이 서버는 LLM 연결 확인을 맡지 않습니다."


class LlmTestRequest(BaseModel):
    """연결 확인 요청. research `LlmTestRequest`와 같은 모양이다."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    provider: Literal["openai", "anthropic"]
    model: str = Field(pattern=r"^[A-Za-z0-9._:/-]{1,100}$")
    api_key: str = Field(min_length=1, max_length=500, repr=False)


def _provider_module():
    """agent의 공급자 모듈을 불러온다. 없으면(ingestion-worker) 501."""
    try:
        import llm_provider
    except ImportError as e:
        raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail=NOT_SUPPORTED_MESSAGE) from e
    return llm_provider


@router.post("/test")
def test_connection(body: LlmTestRequest) -> dict[str, Any]:
    """짧은 호출을 한 번 해 보고 `{ok, message}`를 돌려준다. 실패 사유는 공급자 오류 종류·메시지(키 모양은 가림)."""
    module = _provider_module()
    ok, message = module.test_connection(body.provider, body.model, body.api_key)
    logger.info("LLM 연결 확인: provider=%s, model=%s, ok=%s", body.provider, body.model, ok)
    return {"ok": ok, "message": message}
