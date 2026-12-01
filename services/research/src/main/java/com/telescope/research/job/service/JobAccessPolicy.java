package com.telescope.research.job.service;

import com.telescope.research.job.entity.JobType;

/**
 * 작업 상태를 누가 볼 수 있는지 정하는 대상 도메인의 규칙(#151). 작업은 대상(문서 버전, 분석 실행 등)을 모르므로,
 * 대상 도메인이 자기 작업 종류에 맞게 구현해 빈으로 등록한다({@link JobResultHandler}와 같은 방식).
 * 작업 종류마다 규칙은 하나만 둔다(둘이면 기동 시점에 실패한다). 규칙이 없는 작업 종류는 아무도 볼 수 없다.
 */
public interface JobAccessPolicy {

    /** 이 규칙이 맡는 작업 종류. */
    JobType jobType();

    /**
     * 이 사람이 이 작업의 상태를 볼 수 있는지 확인한다.
     *
     * @param jobId  backend의 작업 ID
     * @param userId 지금 사용자
     * @param admin  지금 사용자가 관리자인지
     * @throws com.telescope.common.exception.BusinessException 볼 수 없으면(대상의 권한 규칙에 맞는 코드)
     */
    void requireView(Long jobId, Long userId, boolean admin);
}
