package com.telescope.research.analysis.dto;

/**
 * 분석 시작 응답. 진행은 {@code GET /api/v1/jobs/{jobId}}로, 결과는 {@code GET /api/v1/analyses/{analysisId}}로 본다.
 */
public record AnalysisStartResponse(Long jobId, Long analysisId) {
}
