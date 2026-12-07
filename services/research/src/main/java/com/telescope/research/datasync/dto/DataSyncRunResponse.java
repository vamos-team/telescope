package com.telescope.research.datasync.dto;

import com.telescope.research.job.entity.JobStatus;

import java.time.LocalDateTime;

/**
 * 적재 실행 하나(관리자 화면).
 *
 * @param id            실행 번호
 * @param source        원천(지금은 {@code dart_xbrl})
 * @param requestedBy   직접 실행한 관리자 ID. 스케줄러가 시작했으면 비어 있다
 * @param createdAt     실행을 만든 시각
 * @param jobId         작업 ID. 진행 상황은 {@code GET /jobs/{jobId}}로도 볼 수 있다
 * @param status        작업 상태
 * @param startedAt     시작 시각
 * @param finishedAt    끝난 시각
 * @param errorMessage  실패 사유
 * @param dataVersionId 이 실행이 만든 판. 성공했을 때만 있다
 * @param active        그 판이 지금 활성인지
 * @param warnings      문서 적재 경고. 작업이 끝나기 전과 경고 수집 전의 이력은 null. 판을 유지했으면 그 이유({@code keptReason})도 여기 있다
 * @param forceRebuild  관리자가 건너뛰기 없이 전체를 다시 만들라고 한 실행인지(#487)
 */
public record DataSyncRunResponse(
        Long id,
        String source,
        Long requestedBy,
        LocalDateTime createdAt,
        Long jobId,
        JobStatus status,
        LocalDateTime startedAt,
        LocalDateTime finishedAt,
        String errorMessage,
        Long dataVersionId,
        boolean active,
        DataSyncWarnings warnings,
        boolean forceRebuild
) {
}
