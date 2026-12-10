package com.telescope.research.report.dto;

import java.util.List;

/**
 * 보고서 생성 접수(#830). 진행 중인 같은 묶음의 보고서가 있으면 그 보고서다.
 *
 * @param reportId 보고서 번호
 * @param runs     묶음마다의 실행(요청 묶음 차례)
 */
public record ReportStartResponse(Long reportId, List<Run> runs) {

    /**
     * @param runId       묶음 실행 번호
     * @param jobId       작업 번호. 진행은 {@code GET /api/v1/jobs/{jobId}}로 본다
     * @param bundleIndex 요청 묶음 차례(0부터)
     */
    public record Run(Long runId, Long jobId, int bundleIndex) {
    }
}
