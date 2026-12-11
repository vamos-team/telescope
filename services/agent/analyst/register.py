"""애널리스트 Agent 등록. docs/ai/agent-analyst-view.md 8장."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from functools import partial
from typing import Any

from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import JobContext
from job_shell.jobs.registry import PipelineRegistry

from analysis import companies
from analysis.llm import LLM
from analysis.register import _number
from analyst.core import AnalystInput, PredictLevers, one_by_one
from analyst.pipeline import run_analyst

log = logging.getLogger(__name__)

InputBuilder = Callable[[JobContext, dict[str, Any]], AnalystInput]

DEFAULT_MODEL = "gpt-6.2-sol"
DEFAULT_LLM_TIMEOUT_SECONDS = 45.0
KINDS = {"ANALYST_VIEW": "view", "ANALYST_INSIGHT": "insight"}
INPUT_BUILDERS: dict[str, InputBuilder] = {}


def predict_levers_of(model_client: Any) -> PredictLevers:
    batched = getattr(model_client, "predict_levers", None)
    return batched if callable(batched) else one_by_one(model_client.predict)


def analyst_pipeline(ctx: JobContext, payload: dict[str, Any], *, kind: str, build_input: InputBuilder,
                     predict_levers: PredictLevers, llm: LLM) -> dict[str, Any]:
    ai = build_input(ctx, payload)
    return run_analyst(ctx, ai, company=payload["company"], kind=kind, predict_levers=predict_levers, llm=llm,
                       year=payload.get("year"))


def _llm() -> LLM:
    from openai import OpenAI

    from prediction.llm import make_openai_llm

    if not os.environ.get("OPENAI_API_KEY"):
        raise ValueError("애널리스트 Agent에는 OPENAI_API_KEY가 필요합니다.")
    timeout = _number("ANALYST_LLM_TIMEOUT_SECONDS", DEFAULT_LLM_TIMEOUT_SECONDS)
    model = os.environ.get("ANALYST_LLM_MODEL") or DEFAULT_MODEL
    return make_openai_llm(OpenAI(timeout=timeout, max_retries=1), model)


def register(registry: PipelineRegistry, model_client: Any, builders: dict[str, InputBuilder] | None = None,
             llm: LLM | None = None) -> list[str]:
    builders = INPUT_BUILDERS if builders is None else builders
    targets = [(name, getattr(JobType, name, None), builders.get(name)) for name in KINDS]
    ready = [(name, job_type, build) for name, job_type, build in targets if job_type is not None and build is not None]
    for name, job_type, build in targets:
        if (name, job_type, build) not in ready:
            log.info("%s는 %s 붙이지 않았습니다", name, "작업 종류가 없어" if job_type is None else "입력 준비가 없어")
    if not ready:
        return []
    llm = llm or _llm()
    predict_levers = predict_levers_of(model_client)
    for name, job_type, build in ready:
        registry.register(job_type, companies.scoped(partial(analyst_pipeline, kind=KINDS[name], build_input=build,
                                            predict_levers=predict_levers, llm=llm)))
        log.info("애널리스트 Agent(%s)를 등록했습니다", name)
    return [name for name, _, _ in ready]
