package com.telescope.research.datasync.dto;

import com.telescope.research.job.entity.JobStatus;

import java.time.LocalDateTime;

/**
 * 지금 진행 중인 적재(#871, 내부 {@code GET /internal/v1/data-sync-runs/active}). CD가 워커 배포를 건너뛸지 판단할 때 본다.
 * 진행 중이 아니면 {@code running}만 false이고 나머지는 비어 있다.
 *
 * @param running   진행 중인 적재가 있는지. 가장 최근 실행의 작업이 끝나지 않았으면(QUEUED·RUNNING) true
 * @param runId     진행 중인 실행 번호
 * @param jobId     그 실행의 작업 ID
 * @param status    작업 상태(QUEUED·RUNNING)
 * @param createdAt 실행을 만든 시각
 * @param startedAt 작업을 시작한 시각. QUEUED면 비어 있다
 */
public record DataSyncActiveResponse(
        boolean running,
        Long runId,
        Long jobId,
        JobStatus status,
        LocalDateTime createdAt,
        LocalDateTime startedAt
) {

    /** 진행 중인 적재가 없을 때의 응답. */
    public static DataSyncActiveResponse none() {
        return new DataSyncActiveResponse(false, null, null, null, null, null);
    }
}
