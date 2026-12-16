package com.telescope.research.aisetting.service;

import com.telescope.research.job.entity.JobType;

import java.util.Arrays;
import java.util.Optional;

/**
 * 모델을 따로 고를 수 있는 기능(#986, docs/backend/admin-ai-settings.md 1장·5장). 기능별 모델이 없으면 기본 모델을 쓴다.
 * 이름({@link #key})은 관리자 API와 설정 JSON에 그대로 쓴다.
 */
public enum AiFeature {
    PREDICTION("prediction"),
    ANALYSIS("analysis"),
    SUMMARY("summary"),
    CARD_PLAN("card_plan"),
    REPORT("report"),
    ANALYST("analyst"),
    INGEST("ingest");

    private final String key;

    AiFeature(String key) {
        this.key = key;
    }

    public String key() {
        return key;
    }

    /** API·JSON의 이름으로 찾는다. 모르는 이름이면 비어 있다. */
    public static Optional<AiFeature> of(String key) {
        return Arrays.stream(values()).filter(f -> f.key.equals(key)).findFirst();
    }

    /** 작업 종류가 쓰는 기능(5장 표). 평가는 질문 생성과 같은 모델을 쓴다. */
    public static AiFeature forJob(JobType jobType) {
        return switch (jobType) {
            case DOCUMENT_PREPARATION, DATA_SYNC -> INGEST;
            case ANALYSIS -> ANALYSIS;
            case PREDICTION, EVALUATION -> PREDICTION;
            case CARD_PLAN -> CARD_PLAN;
            case SUMMARY -> SUMMARY;
            case ANALYST_VIEW, ANALYST_INSIGHT -> ANALYST;
            case REPORT -> REPORT;
        };
    }
}
