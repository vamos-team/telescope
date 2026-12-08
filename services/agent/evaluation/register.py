"""예측 평가(`EVALUATION`) 등록. prediction.register가 함께 부른다(agent 서버의 등록 함수는 하나).

job-shell의 JobType에 EVALUATION이 생기기 전에는 붙이지 않는다(docs/ai/agent-evaluation.md 7.2).
자체 평가(④')는 담당자가 `self_evaluate`를 넘길 때 붙는다.
"""

import logging
from typing import Any

from job_shell.jobs.models import JobType
from job_shell.jobs.pipeline import JobContext
from job_shell.jobs.registry import PipelineRegistry

from evaluation.pipeline import SelfEvaluate, run_evaluation
from evaluation.reports import make_naver_source
from evaluation.self_eval import make_self_doc_source, make_self_evaluator
from evaluation.sources import make_quarter_source
from prediction.pipeline import Target
from prediction.questions import LLM
from prediction.retrieval import RetrievalClient

log = logging.getLogger(__name__)


def register(registry: PipelineRegistry, *, client: RetrievalClient, llm: LLM, target: Target,
             embedder: Any = None, self_evaluate: SelfEvaluate | None = None) -> bool:
    job_type = getattr(JobType, "EVALUATION", None)
    if job_type is None:
        log.info("job-shell에 EVALUATION 작업 종류가 없어 예측 평가를 붙이지 않았습니다")
        return False
    quarter_source = make_quarter_source(client, target)
    report_source = make_naver_source()
    if self_evaluate is None:
        doc_source = make_self_doc_source(client, embedder, target) if embedder is not None else None
        self_evaluate = make_self_evaluator(quarter_source, llm, doc_source=doc_source)

    def evaluation(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
        return run_evaluation(ctx, payload, llm=llm, quarter_source=quarter_source, report_source=report_source,
                              target=target, self_evaluate=self_evaluate)

    registry.register(job_type, evaluation)
    log.info("예측 평가(EVALUATION)를 등록했습니다: 대상 %s", target.stock_name)
    return True
