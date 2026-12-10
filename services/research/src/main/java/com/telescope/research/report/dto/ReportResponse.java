package com.telescope.research.report.dto;

import com.telescope.research.job.entity.JobStatus;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;

/**
 * 보고서 하나(#830, api-spec.md 7.12).
 *
 * @param reportId      보고서 번호
 * @param canvasId      캔버스
 * @param asOfDate      기준 시점
 * @param canvasLastSeq 생성할 때의 캔버스 마지막 변경 번호
 * @param createdAt     만든 시각
 * @param requestedBy   요청한 사람
 * @param createdSource 시작한 요청을 보낸 곳
 * @param runs          묶음마다의 실행(묶음 차례)
 */
public record ReportResponse(Long reportId, Long canvasId, LocalDate asOfDate, Long canvasLastSeq,
                             LocalDateTime createdAt, Long requestedBy, String createdSource, List<Run> runs) {

    /**
     * @param runId         묶음 실행 번호
     * @param jobId         작업 번호
     * @param status        작업 상태
     * @param errorMessage  {@code FAILED}일 때 작업의 사용자 문구
     * @param bundleIndex   묶음 차례(0부터)
     * @param bundleName    묶음 이름
     * @param bundleCardIds 묶음 카드 ID(스냅샷 차례)
     * @param result        다시 확인한 결과({@code schemaVersion}, {@code report}, {@code meta}). 끝나기 전에는 {@code null}
     */
    public record Run(Long runId, Long jobId, JobStatus status, String errorMessage, int bundleIndex,
                      String bundleName, List<String> bundleCardIds, Object result) {
    }
}
