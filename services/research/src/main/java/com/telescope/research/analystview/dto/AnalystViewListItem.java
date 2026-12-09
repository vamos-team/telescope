package com.telescope.research.analystview.dto;

import com.telescope.research.job.entity.JobStatus;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;

/**
 * 애널리스트 Agent 목록의 한 줄(#657). 결과 본문은 싣지 않는다.
 *
 * @param id              실행 번호
 * @param jobId           작업 번호
 * @param status          작업 상태
 * @param asOfDate        기준 시점
 * @param company         대상 회사
 * @param selectedCardIds 고른 카드
 * @param title           요약 제목({@code summary.title}, 카드 {@code text}와 같은 값). 끝나기 전에는 {@code null}
 * @param opinion         투자의견 라벨({@code BUY}·{@code HOLD}·{@code SELL}). 끝나기 전에는 {@code null}
 * @param targetDirection 목표가 방향 라벨({@code UP}·{@code KEEP}·{@code DOWN}). 끝나기 전에는 {@code null}
 * @param requestedBy     요청한 사람
 * @param createdSource   시작한 요청을 보낸 곳({@code web}·{@code stela})
 * @param createdAt       만든 시각
 */
public record AnalystViewListItem(
        Long id,
        Long jobId,
        JobStatus status,
        LocalDate asOfDate,
        String company,
        List<String> selectedCardIds,
        String title,
        String opinion,
        String targetDirection,
        Long requestedBy,
        String createdSource,
        LocalDateTime createdAt
) {
}
