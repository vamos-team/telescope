package com.telescope.research.summary.dto;

import com.telescope.research.job.entity.JobStatus;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;

/**
 * 정리 목록의 한 줄(#630). 결과 본문은 싣지 않는다.
 *
 * @param id              실행 번호
 * @param jobId           작업 번호
 * @param status          작업 상태
 * @param asOfDate        기준 시점
 * @param instruction     지시
 * @param selectedCardIds 고른 카드
 * @param firstClaim      첫 주장 문장. 끝나기 전이거나 주장이 없으면 {@code null}
 * @param requestedBy     요청한 사람
 * @param createdSource   시작한 요청을 보낸 곳({@code web}·{@code stela})
 * @param createdAt       만든 시각
 */
public record SummaryListItem(
        Long id,
        Long jobId,
        JobStatus status,
        LocalDate asOfDate,
        String instruction,
        List<String> selectedCardIds,
        String firstClaim,
        Long requestedBy,
        String createdSource,
        LocalDateTime createdAt
) {
}
