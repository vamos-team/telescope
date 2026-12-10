package com.telescope.research.job.dto;

import java.time.OffsetDateTime;

/**
 * job-shell이 상태 토픽({@code telescope.job.status})에 올리는 작업 상태 이벤트의 payload(#795, job-queue.md).
 * 받는 쪽은 모르는 필드를 무시한다.
 *
 * @param jobId          research 작업 번호(메시지 키와 같다)
 * @param attemptId      실행 한 번의 번호(요청을 받아 실행을 시작할 때마다 새로 만든다). 같은 실행의 RUNNING·최종 상태는 같다
 * @param status         {@code RUNNING} · {@code SUCCEEDED} · {@code FAILED}
 * @param startedAt      실행을 시작한 시각(UTC). 없으면 {@code null}
 * @param finishedAt     끝난 시각(UTC). 최종 상태에만 있다
 * @param errorMessage   실패 사유(사용자용 문구). {@code FAILED}에만 있다
 * @param resultLocation 성공 결과를 저장한 파일 키({@code job-results/{jobId}/{attemptId}.json}). {@code SUCCEEDED}에만 있다
 */
public record JobStatusEvent(
        Long jobId,
        String attemptId,
        String status,
        OffsetDateTime startedAt,
        OffsetDateTime finishedAt,
        String errorMessage,
        String resultLocation
) {
}
