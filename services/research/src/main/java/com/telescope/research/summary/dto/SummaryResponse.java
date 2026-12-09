package com.telescope.research.summary.dto;

import com.telescope.research.job.entity.JobStatus;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

/**
 * 정리 실행 하나(#630, docs/ai/agent-summary.md 7.5).
 *
 * @param id               실행 번호
 * @param canvasId         캔버스 번호
 * @param jobId            작업 번호
 * @param status           작업 상태
 * @param errorMessage     작업이 실패했으면 그 사유
 * @param asOfDate         기준 시점(서버가 캔버스 분기로 정함)
 * @param instruction      지시
 * @param selectedCardIds  고른 카드
 * @param requestedBy      요청한 사람
 * @param createdSource    시작한 요청을 보낸 곳({@code web}·{@code stela})
 * @param canvasLastSeq    실행할 때 캔버스의 마지막 이벤트 번호
 * @param createdAt        만든 시각
 * @param droppedCiteCount 재확인에서 뺀 cite 수. 끝나기 전에는 {@code null}
 * @param droppedChartCount 재확인에서 뺀 차트 수. 끝나기 전에는 {@code null}
 * @param evidenceCards    실행할 때의 근거 카드 스냅샷(고른 카드와 그중 비교·차트 카드의 원본 표). 화면이 "근거 바뀜"을 판단한다
 * @param evidenceLinks    실행할 때 근거 카드 사이의 연결({@code source}, {@code target}, {@code memo})
 * @param result           cite·차트를 다시 확인한 결과 {@code { schemaVersion, summary, meta }}. {@code summary.charts}는 늘 목록이다.
 *                         끝나기 전에는 {@code null}
 */
public record SummaryResponse(
        Long id,
        Long canvasId,
        Long jobId,
        JobStatus status,
        String errorMessage,
        LocalDate asOfDate,
        String instruction,
        List<String> selectedCardIds,
        Long requestedBy,
        String createdSource,
        Long canvasLastSeq,
        LocalDateTime createdAt,
        Integer droppedCiteCount,
        Integer droppedChartCount,
        List<Map<String, Object>> evidenceCards,
        List<Map<String, Object>> evidenceLinks,
        Object result
) {
}
