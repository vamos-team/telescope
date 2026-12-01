package com.telescope.research.prediction.dto;

/**
 * 질문 생성 시작 응답. 진행은 {@code GET /api/v1/jobs/{jobId}}로, 결과는 분석 하나 조회의 {@code questions}로 본다.
 */
public record PredictionStartResponse(Long jobId, Long predictionId) {
}
