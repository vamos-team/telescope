package com.telescope.research.claim.dto;

/**
 * 주장 만들기 시작 응답.
 *
 * @param jobId   진행 상태를 폴링할 작업 번호({@code GET /api/v1/jobs/{jobId}})
 * @param claimId 주장 실행 번호. 끝나면 {@code GET /api/v1/claims/{claimId}}로 결과를 읽고, 캔버스 주장 카드에 담는다
 */
public record ClaimStartResponse(Long jobId, Long claimId) {
}
