package com.telescope.research.cardplan.dto;

import com.telescope.research.job.entity.JobStatus;

import java.time.LocalDate;
import java.time.LocalDateTime;

/**
 * 카드 구성 목록의 한 줄(#527). 배치안 본문은 싣지 않는다.
 *
 * @param id          실행 번호
 * @param jobId       작업 번호
 * @param status      작업 상태
 * @param asOfDate    기준 시점
 * @param prompt      입력한 문장
 * @param cardCount   남은 제안 카드 수. 끝나기 전에는 {@code null}
 * @param requestedBy 요청한 사람
 * @param createdAt   만든 시각
 */
public record CardPlanSummaryResponse(
        Long id,
        Long jobId,
        JobStatus status,
        LocalDate asOfDate,
        String prompt,
        Integer cardCount,
        Long requestedBy,
        LocalDateTime createdAt
) {
}
