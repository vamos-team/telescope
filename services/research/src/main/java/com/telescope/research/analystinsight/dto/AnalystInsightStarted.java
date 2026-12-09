package com.telescope.research.analystinsight.dto;

/**
 * 새로 시작한 연간 실행 한 건(#669).
 *
 * @param analystInsightId 실행 번호
 * @param jobId            작업 번호
 * @param company          회사
 * @param year             연도
 */
public record AnalystInsightStarted(Long analystInsightId, Long jobId, String company, int year) {
}
