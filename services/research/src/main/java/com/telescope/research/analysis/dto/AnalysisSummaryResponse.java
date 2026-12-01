package com.telescope.research.analysis.dto;

import com.telescope.research.job.entity.JobStatus;

import java.time.LocalDate;
import java.time.LocalDateTime;

/**
 * 분석 목록의 한 줄. 결과 본문({@code review})은 크기가 커서 싣지 않고 {@code GET /api/v1/analyses/{id}}로 본다.
 *
 * @param id            분석 실행 번호
 * @param jobId         진행 상태를 폴링할 작업 번호
 * @param status        작업 상태({@code QUEUED}·{@code RUNNING}·{@code SUCCEEDED}·{@code FAILED})
 * @param asOfDate      기준 시점(캔버스 분기의 마지막 날)
 * @param userInput     이번 실행의 검토 기준. 없으면 {@code null}
 * @param requestedBy   만든 사람(사용자 ID)
 * @param canvasLastSeq 분석한 캔버스 상태의 마지막 편집 번호. 지금 캔버스와 다르면 화면이 "캔버스가 바뀌었다"를 보인다
 * @param createdAt     만든 시각
 */
public record AnalysisSummaryResponse(
        Long id,
        Long jobId,
        JobStatus status,
        LocalDate asOfDate,
        String userInput,
        Long requestedBy,
        Long canvasLastSeq,
        LocalDateTime createdAt
) {
}
