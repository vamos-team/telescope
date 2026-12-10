package com.telescope.research.report.dto;

import com.telescope.research.job.entity.JobStatus;

import java.time.LocalDateTime;
import java.util.List;

/**
 * 보고서 목록의 한 줄(#830). 결과 본문은 싣지 않는다.
 *
 * @param reportId      보고서 번호
 * @param createdAt     만든 시각
 * @param requestedBy   요청한 사람
 * @param createdSource 시작한 요청을 보낸 곳({@code web}·{@code stela})
 * @param runs          묶음마다의 실행(묶음 차례)
 */
public record ReportListItem(Long reportId, LocalDateTime createdAt, Long requestedBy, String createdSource,
                             List<Run> runs) {

    /**
     * @param runId      묶음 실행 번호
     * @param status     작업 상태
     * @param bundleName 묶음 이름
     * @param title      결과의 {@code report.title}. 끝나기 전에는 {@code null}
     */
    public record Run(Long runId, JobStatus status, String bundleName, String title) {
    }
}
