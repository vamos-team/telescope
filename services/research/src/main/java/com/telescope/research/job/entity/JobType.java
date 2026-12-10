package com.telescope.research.job.entity;

public enum JobType {
    DOCUMENT_PREPARATION,
    ANALYSIS,
    PREDICTION,
    /** 프롬프트 카드 구성(#527, docs/backend/card-plan.md). 대상은 {@code CardPlanRun}이 {@code jobId}로 가리킨다 */
    CARD_PLAN,
    /** 예측 평가(#289, docs/ai/agent-evaluation.md). 대상은 {@code EvaluationRun}이 {@code jobId}로 가리킨다 */
    EVALUATION,
    /** 정리(#630, docs/ai/agent-summary.md). 대상은 {@code SummaryRun}이 {@code jobId}로 가리킨다 */
    SUMMARY,
    /** 애널리스트 의견(#657, docs/backend/analyst-view.md). 대상은 {@code AnalystViewRun}이 {@code jobId}로 가리킨다 */
    ANALYST_VIEW,
    /** 둘러보기 연간 애널리스트 Agent(#669). 대상은 {@code AnalystInsightRun}이 {@code jobId}로 가리킨다 */
    ANALYST_INSIGHT,
    /** 보고서 생성(#830, docs/ai/agent-report.md). 대상은 {@code ReportRun}이 {@code jobId}로 가리킨다(묶음 하나에 작업 하나) */
    REPORT,
    /** 재무 데이터 적재(#135). 대상은 {@code DataSyncRun}이 {@code jobId}로 가리킨다 */
    DATA_SYNC
}
