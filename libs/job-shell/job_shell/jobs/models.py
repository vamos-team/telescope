from dataclasses import dataclass
from enum import StrEnum


class JobStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class JobType(StrEnum):
    DOCUMENT_PREPARATION = "document-preparation"
    ANALYSIS = "analysis"
    PREDICTION = "prediction"
    # 프롬프트 카드 구성(#527, docs/backend/card-plan.md). 문장으로 캔버스 카드·연결 배치안을 만든다
    CARD_PLAN = "card-plan"
    # 예측 평가(#289, docs/ai/agent-evaluation.md). 질문 생성 결과를 기준 시점 이후 리포트·실적과 견준다
    EVALUATION = "evaluation"
    # 정리(#627·#630, docs/ai/agent-summary.md). 고른 근거 카드를 지시한 방식으로 주장 목록·정리 본문으로 정리한다
    SUMMARY = "summary"
    # 애널리스트 의견(#657, docs/backend/analyst-view.md). 고른 카드로 예측모델의 투자의견·목표가 방향과 요약을 만든다
    ANALYST_VIEW = "analyst-view"
    # 둘러보기 연간 애널리스트 Agent(#669·#670). 고른 카드 없이 서버가 정한 문서로 회사·연도 결과를 만든다
    ANALYST_INSIGHT = "analyst-insight"
    # 보고서 생성(#830, docs/ai/agent-report.md). 메모와 이어진 카드 묶음 하나로 보고서 한 편을 만든다(ai-contract 2.21)
    REPORT = "report"
    DATA_SYNC = "data-sync"


@dataclass(frozen=True)
class Job:
    job_id: str
    job_type: JobType
    status: JobStatus
    result_json: str | None
    error_message: str | None
    created_at: str
    started_at: str | None
    finished_at: str | None
