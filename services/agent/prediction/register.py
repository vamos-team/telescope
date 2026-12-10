"""job-shell 등록 함수: `PIPELINE_ENTRYPOINT=prediction.register:register`.

서버를 켤 때 모델 서빙 클라이언트와 공급원을 한 번만 만들고 질문 생성(`PREDICTION`)을 붙인다.
검토(`ANALYSIS`)는 `analysis.register`를 불러 함께 붙인다(#357). 서버의 등록 함수가 하나이기 때문이다.
"""

import logging
import os
from functools import partial
from typing import Any

from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import JobContext
from job_shell.jobs.registry import PipelineRegistry
from job_shell.metrics import PREDICTION_REMOVED

from analysis.register import register as register_analysis
from analyst.input import build_analyst_input, build_company_input
from analyst.register import register as register_analyst
from card_plan.register import register as register_card_plan
from evaluation.register import register as register_evaluation
from prediction.embed import QueryEmbedder
from prediction.llm import openai_llm_from_env
from prediction.model_client import ModelServerClient
from prediction.pipeline import BYPASS_MAX_CHUNKS, Target, load_predictor, resolve_target, run_prediction
from prediction.retrieval import RetrievalClient
from prediction.sources import make_doc_source, make_fin_source
from report.register import register as register_report
from summary.register import register as register_summary

log = logging.getLogger(__name__)


def _positive_int(name: str, default: int) -> int:
    """설정이 틀리면 첫 작업이 아니라 서버를 켤 때, 어느 변수인지 밝혀 실패한다."""
    raw = (os.environ.get(name) or "").strip()
    try:
        value = int(raw) if raw else default
    except ValueError:
        value = 0
    if value < 1:
        raise ValueError(f"{name}는 1 이상 정수여야 합니다.")
    return value


def count_removed(result: dict[str, Any]) -> None:
    meta = result.get("meta") or {}
    for kind, count in (("question", meta.get("droppedQuestions") or 0), ("text", len(meta.get("blankedTexts") or [])),
                        ("cite", meta.get("droppedCites") or 0)):
        PREDICTION_REMOVED.labels(kind).inc(count)


def register(registry: PipelineRegistry) -> None:
    # 설정이 빠졌으면 첫 작업이 아니라 서버를 켤 때 실패하게, 설정부터 읽는다
    client = RetrievalClient.from_env()
    llm = openai_llm_from_env()
    # 요청에 회사 정보가 없을 때만 쓰는 기본 대상. 작업마다 검토 주장·허용 문서의 회사로 정한다(#497)
    default_target = Target.from_env()
    bypass_max_chunks = _positive_int("PREDICTION_BYPASS_MAX_CHUNKS", BYPASS_MAX_CHUNKS)
    model_client = ModelServerClient.from_env()
    backend, predict = load_predictor(model_client)
    embedder = QueryEmbedder(model_client)

    def prediction(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
        target = resolve_target(payload, default_target)
        result = run_prediction(ctx, payload, predict=predict, backend=backend, llm=llm,
                                fin_source=make_fin_source(client, target),
                                doc_source=make_doc_source(client, embedder, target), target=target,
                                bypass_max_chunks=bypass_max_chunks)
        count_removed(result)
        return result

    registry.register(JobType.PREDICTION, prediction)
    log.info("질문 생성(PREDICTION)을 등록했습니다: %s, 기본 대상 %s", backend, default_target.stock_name)

    # agent 서버의 등록 함수는 하나라 검토도 여기서 붙인다(#357)
    register_analysis(registry, embedder)  # 모델 서빙 클라이언트를 함께 쓰게 같은 임베더를 넘긴다
    register_evaluation(registry, client=client, llm=llm, target=default_target, embedder=embedder)
    register_card_plan(registry, embedder)  # 카드 구성(#526)도 같은 임베더를 쓴다
    register_summary(registry)  # 요약 에이전트(#627·#660). job-shell에 SUMMARY가 있을 때만 붙는다
    register_analyst(registry, model_client, builders={"ANALYST_VIEW": partial(build_analyst_input, client=client),
                                                       "ANALYST_INSIGHT": partial(build_company_input, client=client)})
    register_report(registry, client, model_client)  # 보고서 에이전트(#831). job-shell에 REPORT가 있을 때만 붙는다
