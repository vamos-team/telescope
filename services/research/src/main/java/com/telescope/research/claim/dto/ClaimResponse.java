package com.telescope.research.claim.dto;

import com.telescope.research.job.entity.JobStatus;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

/**
 * 주장 실행 하나. 작업이 끝나기 전에는 {@code claim}·{@code droppedCiteCount}가 비어 있다.
 *
 * @param id               주장 실행 번호
 * @param canvasId         캔버스
 * @param jobId            작업 번호
 * @param status           작업 상태
 * @param errorMessage     실패 사유(사용자에게 보여도 되는 문장). 실패가 아니면 {@code null}
 * @param asOfDate         기준 시점
 * @param userPrompt       입력한 주장 방향
 * @param selectedCardIds  고른 카드
 * @param requestedBy      만든 사람
 * @param canvasLastSeq    실행할 때 캔버스 상태의 마지막 편집 번호
 * @param createdAt        만든 시각
 * @param warnings         ai가 남긴 경고({@code meta.warnings})
 * @param skippedCards     ai가 펼치지 못한 카드({@code meta.skippedCards})
 * @param droppedCiteCount research가 근거 재확인(범위·기준 시점)으로 뺀 근거 수
 * @param claim            주장 결과(docs/ai/agent-claim.md 7.3 {@code claim}, 근거 재확인을 거친 것)
 */
public record ClaimResponse(
        Long id,
        Long canvasId,
        Long jobId,
        JobStatus status,
        String errorMessage,
        LocalDate asOfDate,
        String userPrompt,
        List<String> selectedCardIds,
        Long requestedBy,
        Long canvasLastSeq,
        LocalDateTime createdAt,
        List<String> warnings,
        List<Map<String, Object>> skippedCards,
        Integer droppedCiteCount,
        Object claim
) {
}
