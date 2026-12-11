"""보고서 에이전트(`REPORT`) 등록. 질문 생성 등록 함수(`prediction.register:register`)가 이 함수를 함께 부른다.

job-shell의 JobType에 REPORT가 없으면 붙이지 않는다(요약과 같다, ai-contract 2.21). 그때는 설정도 읽지 않는다.

| 변수 | 기본 | 뜻 |
|---|---|---|
| `REPORT_LLM_MODEL` | `gpt-6.2-sol` | 보고서 LLM 모델. 다른 에이전트의 모델 변수는 따르지 않는다 |
| `REPORT_LLM_TIMEOUT_SECONDS` | 45 | LLM 호출 한 번의 시간 제한 |
"""

from __future__ import annotations

import logging
import os
from functools import partial
from typing import Any

from job_shell.jobs.models import JobType
from job_shell.jobs.registry import PipelineRegistry

from analysis import companies
from analysis.register import _number
from analysis.retrieval import RetrievalClient, chart_source, filing_table_source, uploaded_document_source
from analyst.input import build_company_input
from analyst.register import predict_levers_of
from card_plan.llm import make_openai_tool_llm
from card_plan.telemetry import record_llm_call
from prediction.retrieval import RetrievalClient as InputClient
from report.pipeline import make_report_pipeline
from summary.documents import news_source, public_doc_source
from summary.expand import SummarySources

log = logging.getLogger(__name__)

DEFAULT_LLM_TIMEOUT_SECONDS = 45.0
# 도구 호출 반복으로 묶음 자료를 읽고 숫자 확인을 통과하는 글을 써야 해 카드 구성·요약과 같은 중간 등급을 쓴다
DEFAULT_MODEL = "gpt-6.2-sol"


def report_model() -> str:
    return os.environ.get("REPORT_LLM_MODEL") or DEFAULT_MODEL


def register(registry: PipelineRegistry, input_client: InputClient | None, model_client: Any) -> bool:
    """붙였으면 True. input_client: 참고 의견 입력(`build_company_input`)용 retrieval 클라이언트. 질문 생성과 같은 것을
    넘기고, 없으면 환경 변수로 만든다. 도구와 카드 펼치기는 `analysis.retrieval` 클라이언트를 따로 만든다."""
    job_type = getattr(JobType, "REPORT", None)
    if job_type is None:
        log.info("job-shell에 REPORT 작업 종류가 없어 보고서 에이전트를 붙이지 않았습니다")
        return False
    from openai import OpenAI

    timeout = _number("REPORT_LLM_TIMEOUT_SECONDS", DEFAULT_LLM_TIMEOUT_SECONDS)
    if not os.environ.get("OPENAI_API_KEY"):
        raise ValueError("보고서 에이전트에는 OPENAI_API_KEY가 필요합니다.")
    client = RetrievalClient.from_env()
    input_client = input_client or InputClient.from_env()
    model = report_model()
    sources = SummarySources(tables=filing_table_source(client), doc_card=uploaded_document_source(client),
                             charts=chart_source(client), public_doc=public_doc_source(client),
                             news=news_source(client))
    tool_llm = make_openai_tool_llm(OpenAI(timeout=timeout, max_retries=1), model, on_call=record_llm_call)
    registry.register(job_type, companies.scoped(make_report_pipeline(tool_llm, client, sources,
                                                     partial(build_company_input, client=input_client),
                                                     predict_levers_of(model_client))))
    log.info("보고서 에이전트(REPORT)를 등록했습니다: 모델 %s, LLM 시간 제한 %g초", model, timeout)
    return True
