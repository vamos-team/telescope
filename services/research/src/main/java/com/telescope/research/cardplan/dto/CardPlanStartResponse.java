package com.telescope.research.cardplan.dto;

/**
 * 카드 구성 시작 응답. 진행은 {@code GET /api/v1/jobs/{jobId}}로, 결과는 {@code GET /api/v1/card-plans/{planId}}로 본다.
 *
 * @param jobId  작업 번호
 * @param planId 카드 구성 실행 번호
 */
public record CardPlanStartResponse(Long jobId, Long planId) {
}
