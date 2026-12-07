package com.telescope.research.cardplan.dto;

import com.telescope.research.job.entity.JobStatus;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;

/**
 * 카드 구성 실행 하나(#527, docs/backend/card-plan.md 7.3).
 *
 * @param id            실행 번호
 * @param canvasId      캔버스 번호
 * @param jobId         작업 번호
 * @param status        작업 상태
 * @param errorMessage  작업이 실패했으면 그 사유
 * @param asOfDate      기준 시점(서버가 캔버스 분기로 정함)
 * @param prompt        입력한 문장
 * @param requestedBy   요청한 사람
 * @param canvasLastSeq 실행할 때 캔버스의 마지막 이벤트 번호
 * @param createdAt     만든 시각
 * @param droppedCount  재확인에서 뺀 카드·연결과 지운 {@code memo}·{@code reason} 수. 끝나기 전에는 {@code null}
 * @param warnings      사용자에게 보일 안내(빈 배치안의 이유 등)
 * @param plan          범위를 다시 확인한 배치안 {@code { cards, links }}. 끝나기 전에는 {@code null}
 */
public record CardPlanResponse(
        Long id,
        Long canvasId,
        Long jobId,
        JobStatus status,
        String errorMessage,
        LocalDate asOfDate,
        String prompt,
        Long requestedBy,
        Long canvasLastSeq,
        LocalDateTime createdAt,
        Integer droppedCount,
        List<String> warnings,
        Object plan
) {
}
