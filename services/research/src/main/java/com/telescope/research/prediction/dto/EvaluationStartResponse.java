package com.telescope.research.prediction.dto;

/**
 * 예측 평가 시작 응답(#289). 진행은 {@code GET /api/v1/jobs/{jobId}}로, 결과는 분석 하나 조회의 {@code evaluation}으로 본다.
 */
public record EvaluationStartResponse(Long jobId, Long evaluationId) {
}
