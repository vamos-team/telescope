"""카드 구성(`CARD_PLAN`) 등록. 질문 생성 등록 함수(`prediction.register:register`)가 이 함수를 함께 부른다.

agent 서버의 `PIPELINE_ENTRYPOINT`는 하나라서 검토와 같은 방식으로 붙인다(#357). 설정이 틀리면 첫 작업이 아니라 서버를 켤 때 실패한다.

| 변수 | 기본 | 뜻 |
|---|---|---|
| `CARD_PLAN_LLM_MODEL` | `gpt-6.2-sol` | 카드 구성 LLM 모델. 다른 에이전트의 모델 변수(`ANALYSIS_LLM_MODEL` 등)는 따르지 않는다(#586) |
| `CARD_PLAN_LLM_TIMEOUT_SECONDS` | 45 | LLM 호출 한 번의 시간 제한 |

같은 모델로 문장 해석(JSON 출력)과 도구 호출 루프(#615)를 부른다.
"""

from __future__ import annotations

import logging
import os

from job_shell.jobs.models import JobType
from job_shell.jobs.registry import PipelineRegistry

from analysis.register import _number, with_message
from analysis.retrieval import RetrievalClient, document_search
from card_plan.llm import make_openai_tool_llm
from card_plan.pipeline import ACCOUNTS, make_card_plan_pipeline
from card_plan.telemetry import record_llm_call
from prediction.embed import QueryEmbedder
from prediction.model_client import ModelServerClient

log = logging.getLogger(__name__)

LLM_FAILED = "관련 카드를 찾지 못했습니다. 잠시 뒤 다시 시도하세요."
DEFAULT_LLM_TIMEOUT_SECONDS = 45.0
# 낱말 정규화(예: 앤트로픽 → Anthropic)·사건 → 계정 고르기가 모델 지식에 기대서 중간 등급을 쓴다(#586).
# 도구 호출 루프(#615)는 요청 한 번에 LLM을 여러 번 부른다(조회 도구 40회 상한)
DEFAULT_MODEL = "gpt-6.2-sol"


def card_plan_model() -> str:
    return os.environ.get("CARD_PLAN_LLM_MODEL") or DEFAULT_MODEL


def register(registry: PipelineRegistry, embedder: QueryEmbedder | None = None) -> None:
    """embedder: 질문 생성과 같은 인스턴스를 넘기면 임베딩 모델을 한 번만 올린다."""
    from openai import OpenAI

    from prediction.llm import make_openai_llm

    timeout = _number("CARD_PLAN_LLM_TIMEOUT_SECONDS", DEFAULT_LLM_TIMEOUT_SECONDS)
    if not os.environ.get("OPENAI_API_KEY"):
        raise ValueError("카드 구성에는 OPENAI_API_KEY가 필요합니다.")
    client = RetrievalClient.from_env()
    model = card_plan_model()
    openai = OpenAI(timeout=timeout, max_retries=1)
    llm = with_message(make_openai_llm(openai, model, on_call=record_llm_call), LLM_FAILED)
    search = document_search(client, embedder or QueryEmbedder(ModelServerClient.from_env()))
    pipeline = make_card_plan_pipeline(
        llm, make_openai_tool_llm(openai, model, on_call=record_llm_call), client, ACCOUNTS, search
    )
    registry.register(JobType.CARD_PLAN, pipeline)
    log.info("카드 구성(CARD_PLAN)을 등록했습니다: 모델 %s, LLM 시간 제한 %g초", model, timeout)
