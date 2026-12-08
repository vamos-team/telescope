package com.telescope.research.summary.dto;

/**
 * 정리 시작 응답. 진행은 {@code GET /api/v1/jobs/{jobId}}로, 결과는 {@code GET /api/v1/summaries/{summaryId}}로 본다.
 *
 * @param jobId     작업 번호
 * @param summaryId 정리 실행 번호
 */
public record SummaryStartResponse(Long jobId, Long summaryId) {
}
