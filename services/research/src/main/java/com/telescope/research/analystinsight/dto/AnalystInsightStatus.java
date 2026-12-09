package com.telescope.research.analystinsight.dto;

/** 둘러보기 연간 애널리스트 Agent 결과의 상태(#669, api-spec.md 7.11). */
public enum AnalystInsightStatus {
    /** 지금 활성 판으로 만든 결과가 있다. */
    READY,
    /** 결과는 없고 만드는 중이다. */
    PENDING,
    /** 결과는 없고 마지막 실행이 실패했다. */
    FAILED,
    /** 지금 활성 판으로 만든 실행이 없다(또는 판이 없다). */
    NONE
}
