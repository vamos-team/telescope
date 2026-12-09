package com.telescope.research.analystinsight.dto;

import java.time.LocalDate;
import java.time.LocalDateTime;

/**
 * 둘러보기 연간 애널리스트 Agent 결과(#669, api-spec.md 7.11).
 *
 * @param company           회사
 * @param year              연도
 * @param status            상태. {@code READY}일 때만 결과가 있다
 * @param analystInsightId  보여 주는 실행 번호(READY면 결과의 실행, PENDING·FAILED면 그 실행). NONE이면 {@code null}
 * @param jobId             그 실행의 작업 번호
 * @param asOfDate          기준 시점(그해 12월 31일)
 * @param dataVersionId     그 실행의 재무 데이터 판
 * @param errorMessage      FAILED면 실패 사유
 * @param createdAt         그 실행을 만든 시각
 * @param droppedCiteCount  재확인에서 뺀 cite 수. READY가 아니면 {@code null}
 * @param result            다시 확인한 결과(ai-contract 2.20 모양). READY가 아니면 {@code null}
 */
public record AnalystInsightResponse(
        String company,
        int year,
        AnalystInsightStatus status,
        Long analystInsightId,
        Long jobId,
        LocalDate asOfDate,
        Long dataVersionId,
        String errorMessage,
        LocalDateTime createdAt,
        Integer droppedCiteCount,
        Object result
) {
}
