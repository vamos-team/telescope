package com.telescope.research.job.entity;

public enum JobType {
    DOCUMENT_PREPARATION,
    ANALYSIS,
    PREDICTION,
    /** 프롬프트 카드 구성(#527, docs/backend/card-plan.md). 대상은 {@code CardPlanRun}이 {@code jobId}로 가리킨다 */
    CARD_PLAN,
    /** 재무 데이터 적재(#135). 대상은 {@code DataSyncRun}이 {@code jobId}로 가리킨다 */
    DATA_SYNC
}
