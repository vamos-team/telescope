"""검토(`ANALYSIS`) 등록. 질문 생성 등록 함수(`prediction.register:register`)가 이 함수를 함께 부른다.

agent 서버의 `PIPELINE_ENTRYPOINT`는 하나라서 질문 생성과 검토가 한 등록 함수를 쓴다(#357).
설정이 틀리면 첫 작업이 아니라 서버를 켤 때, 어느 변수인지 밝혀 실패한다.

| 변수 | 기본 | 뜻 |
|---|---|---|
| `ANALYSIS_LLM_MODEL` | `PREDICTION_LLM_MODEL`, 없으면 질문 생성 기본 모델 | 검토 LLM 모델 |
| `ANALYSIS_LLM_TIMEOUT_SECONDS` | 45 | LLM 호출 한 번의 시간 제한(연결 재시도 1번은 따로) |
| `ANALYSIS_DEADLINE_SECONDS` | 180 | 이 시간이 지나면 남은 다시 찾기를 멈춘다(설계 문서 5.6) |
| `ANALYSIS_MAX_CONCURRENCY` | 4 | 판정 회차의 동시 LLM 호출 수 |
| `ANALYSIS_TIMEOUT_SECONDS` | 600 | job-shell 작업 상한. 여기서는 읽어서 위 상한과 견주기만 한다 |
"""

import logging
import math
import os
from typing import Any

from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import PipelineError
from job_shell.jobs.registry import PipelineRegistry

from analysis import companies
from analysis.graph import DEFAULT_MAX_CONCURRENCY, make_analysis_pipeline
from analysis.llm import LLM
from analysis.retrieval import (
    METRIC_TAGS,
    RetrievalClient,
    chart_source,
    document_search,
    document_search_many,
    filing_table_source,
    uploaded_document_source,
)
from analysis.sources import Sources
from prediction.embed import QueryEmbedder
from prediction.model_client import ModelServerClient

log = logging.getLogger(__name__)

LLM_FAILED = "검토 결과를 만들지 못했습니다."
DEFAULT_LLM_TIMEOUT_SECONDS = 45.0
DEFAULT_DEADLINE_SECONDS = 180.0
JOB_TIMEOUT_SECONDS = 600.0  # job-shell `analysis_timeout_seconds` 기본값
# 상한이 지난 뒤에도 진행 중인 판정 회차 하나와 정리 글 쓰기(각각 다시 부르기 포함)가 끝나야 한다.
# 호출 한 번 = 시간 제한 × 2(연결 재시도), 단계 하나 = 호출 2번(형식 틀림 다시 부르기)
TAIL_STEPS = 2
CALLS_PER_STEP = 2
ATTEMPTS_PER_CALL = 2


def _number(name: str, default: float, *, integer: bool = False) -> float:
    raw = (os.environ.get(name) or "").strip()
    try:
        value = (int(raw) if integer else float(raw)) if raw else default
    except ValueError:
        value = 0
    if not math.isfinite(value) or value <= 0:  # nan·inf는 float()를 통과하고 비교가 모두 거짓이라 따로 막는다
        raise ValueError(f"{name}는 0보다 큰 {'정수' if integer else '수'}여야 합니다.")
    return value


def check_deadline(deadline: float, llm_timeout: float, job_timeout: float) -> None:
    """상한 뒤에 남은 단계가 끝나도 job-shell 작업 상한 안이어야 한다. 아니면 작업이 결과 없이 시간 초과로 끝난다.

    상한이 지난 뒤 시작하는 다시 찾기 판정과 분해추정은 LLM을 부르지 않으므로(judge, estimate), 남는 것은 그때 진행 중인
    판정 묶음 또는 분해추정 묶음 하나와 정리 글 쓰기다. 주장이 많아 여러 묶음으로 나뉘어도 이 두 단계만 남는다.
    """
    tail = TAIL_STEPS * CALLS_PER_STEP * ATTEMPTS_PER_CALL * llm_timeout
    if deadline + tail > job_timeout:
        raise ValueError(
            f"ANALYSIS_DEADLINE_SECONDS({deadline:g}) + LLM 마무리 최대 {tail:g}초가 "
            f"ANALYSIS_TIMEOUT_SECONDS({job_timeout:g})를 넘습니다. 상한이나 LLM 시간 제한을 줄이세요."
        )


def analysis_llm_from_env(timeout: float) -> LLM:
    """질문 생성의 OpenAI 호출(`prediction.llm.make_openai_llm`)을 다시 쓰고, 실패 문구만 검토에 맞게 바꾼다."""
    from openai import OpenAI

    from prediction.llm import DEFAULT_MODEL, make_openai_llm

    if not os.environ.get("OPENAI_API_KEY"):
        raise ValueError("검토에는 OPENAI_API_KEY가 필요합니다.")
    model = os.environ.get("ANALYSIS_LLM_MODEL") or os.environ.get("PREDICTION_LLM_MODEL") or DEFAULT_MODEL
    return with_message(make_openai_llm(OpenAI(timeout=timeout, max_retries=1), model), LLM_FAILED)


def with_message(llm: LLM, message: str) -> LLM:
    def call(messages: list[dict[str, str]], schema: dict[str, Any]) -> Any:
        try:
            return llm(messages, schema)
        except PipelineError:
            raise PipelineError(message) from None

    return call


def register(registry: PipelineRegistry, embedder: QueryEmbedder | None = None) -> None:
    """embedder: 질문 생성과 같은 인스턴스를 넘기면 임베딩 모델을 한 번만 올린다."""
    llm_timeout = _number("ANALYSIS_LLM_TIMEOUT_SECONDS", DEFAULT_LLM_TIMEOUT_SECONDS)
    deadline = _number("ANALYSIS_DEADLINE_SECONDS", DEFAULT_DEADLINE_SECONDS)
    concurrency = int(_number("ANALYSIS_MAX_CONCURRENCY", DEFAULT_MAX_CONCURRENCY, integer=True))
    check_deadline(deadline, llm_timeout, _number("ANALYSIS_TIMEOUT_SECONDS", JOB_TIMEOUT_SECONDS))

    client = RetrievalClient.from_env()
    llm = analysis_llm_from_env(llm_timeout)
    embedder = embedder or QueryEmbedder(ModelServerClient.from_env())
    sources = Sources(
        tables=filing_table_source(client),
        doc_card=uploaded_document_source(client),
        search=document_search(client, embedder),
        search_many=document_search_many(client, embedder),
        tags=METRIC_TAGS,
        charts=chart_source(client),
    )
    registry.register(JobType.ANALYSIS, companies.scoped(make_analysis_pipeline(llm, sources, concurrency, deadline)))
    log.info("검토(ANALYSIS)를 등록했습니다: 상한 %g초, LLM 시간 제한 %g초, 동시 %d", deadline, llm_timeout, concurrency)
