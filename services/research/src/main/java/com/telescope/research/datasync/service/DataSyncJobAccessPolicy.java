package com.telescope.research.datasync.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobAccessPolicy;
import org.springframework.stereotype.Component;

/** 재무 데이터 적재 작업의 상태는 관리자만 본다(#151). 적재 실행·이력 API와 같은 규칙이다. */
@Component
public class DataSyncJobAccessPolicy implements JobAccessPolicy {

    /** 재무 데이터 적재 작업을 맡는다. */
    @Override
    public JobType jobType() {
        return JobType.DATA_SYNC;
    }

    /**
     * 관리자만 통과한다.
     *
     * @throws BusinessException 관리자가 아니면 {@code A004}
     */
    @Override
    public void requireView(Long jobId, Long userId, boolean admin) {
        if (!admin) {
            throw new BusinessException(ErrorCode.ACCESS_DENIED);
        }
    }
}
