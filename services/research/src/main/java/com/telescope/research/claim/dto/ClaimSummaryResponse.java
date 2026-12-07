package com.telescope.research.claim.dto;

import com.telescope.research.job.entity.JobStatus;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;

/**
 * 캔버스의 주장 실행 목록 한 줄. 결과 본문은 싣지 않는다.
 *
 * @param id              주장 실행 번호
 * @param jobId           작업 번호
 * @param status          작업 상태(저장된 값)
 * @param asOfDate        기준 시점
 * @param userPrompt      입력한 주장 방향
 * @param selectedCardIds 고른 카드
 * @param statement       만든 주장 문장. 끝나기 전이면 {@code null}
 * @param requestedBy     만든 사람
 * @param createdAt       만든 시각
 */
public record ClaimSummaryResponse(
        Long id,
        Long jobId,
        JobStatus status,
        LocalDate asOfDate,
        String userPrompt,
        List<String> selectedCardIds,
        String statement,
        Long requestedBy,
        LocalDateTime createdAt
) {
}
