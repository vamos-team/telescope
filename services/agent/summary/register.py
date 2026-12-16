"""요약 에이전트(`SUMMARY`) 등록. 질문 생성 등록 함수(`prediction.register:register`)가 이 함수를 함께 부른다.

job-shell의 JobType에 SUMMARY가 생기기 전에는 붙이지 않는다(backend #630, docs/ai/agent-summary.md 7.1).
그때는 설정도 읽지 않아, 변수가 없어도 서버가 켜진다.

| 변수 | 기본 | 뜻 |
|---|---|---|
| `SUMMARY_LLM_MODEL` | `gpt-6.2-sol` | 요약 LLM 모델. 다른 에이전트의 모델 변수는 따르지 않는다 |
| `SUMMARY_LLM_TIMEOUT_SECONDS` | 45 | LLM 호출 한 번의 시간 제한 |
"""

from __future__ import annotations

import logging
from functools import partial

from job_shell.jobs.models import JobType
from job_shell.jobs.registry import PipelineRegistry

from analysis import companies
from analysis.register import _number
from analysis.retrieval import RetrievalClient, chart_source, filing_table_source, uploaded_document_source
from summary.documents import news_source, public_doc_source
from summary.expand import SummarySources
from summary.pipeline import build_summary

log = logging.getLogger(__name__)

DEFAULT_LLM_TIMEOUT_SECONDS = 45.0
# 숫자가 든 근거 줄 수백 개를 읽고 cite를 빠짐없이 달아야 해 카드 구성과 같은 중간 등급을 쓴다
DEFAULT_MODEL = "gpt-6.2-sol"


def summary_model() -> str:
    """SUMMARY_LLM_MODEL. 비면 openai는 DEFAULT_MODEL, anthropic은 ValueError(#983)."""
    import llm_provider

    return llm_provider.model("SUMMARY_LLM_MODEL", openai_default=DEFAULT_MODEL)


def register(registry: PipelineRegistry) -> bool:
    job_type = getattr(JobType, "SUMMARY", None)
    if job_type is None:
        log.info("job-shell에 SUMMARY 작업 종류가 없어 요약 에이전트를 붙이지 않았습니다")
        return False
    import llm_provider

    timeout = _number("SUMMARY_LLM_TIMEOUT_SECONDS", DEFAULT_LLM_TIMEOUT_SECONDS)
    provider = llm_provider.from_env("요약 에이전트", timeout)
    client = RetrievalClient.from_env()
    model = summary_model()
    sources = SummarySources(tables=filing_table_source(client), doc_card=uploaded_document_source(client),
                             charts=chart_source(client), public_doc=public_doc_source(client),
                             news=news_source(client))
    # 공급자 오류 문구는 write가 요약 문구로 바꾼다
    llm = provider.json_llm(model)
    registry.register(job_type, companies.scoped(partial(build_summary, sources=sources, llm=llm)))
    log.info("요약 에이전트(SUMMARY)를 등록했습니다: 모델 %s, LLM 시간 제한 %g초", model, timeout)
    return True
