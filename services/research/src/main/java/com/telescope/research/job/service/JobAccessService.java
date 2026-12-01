package com.telescope.research.job.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.job.entity.JobType;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.util.EnumMap;
import java.util.List;
import java.util.Map;

/**
 * 작업 상태 조회 권한(#151). 작업 종류에 맞는 대상 도메인의 {@link JobAccessPolicy}로 확인한다.
 * 규칙이 없는 작업 종류는 거절한다(모르면 막는다). 결정은 {@code docs/backend/job.md} 4.3.
 */
@Slf4j
@Service
public class JobAccessService {

    private final JobService jobService;
    private final Map<JobType, JobAccessPolicy> policies;

    /**
     * 작업 종류별 규칙을 모은다.
     *
     * @throws IllegalStateException 같은 작업 종류의 규칙이 둘 이상일 때
     */
    public JobAccessService(JobService jobService, List<JobAccessPolicy> policies) {
        this.jobService = jobService;
        this.policies = new EnumMap<>(JobType.class);
        for (JobAccessPolicy policy : policies) {
            if (this.policies.putIfAbsent(policy.jobType(), policy) != null) {
                throw new IllegalStateException("작업 종류 " + policy.jobType() + "의 조회 권한 규칙이 둘 이상입니다.");
            }
        }
    }

    /**
     * 이 사람이 이 작업의 상태를 볼 수 있는지 확인한다. 상태를 조회(ai 호출, 시작 요청 다시 보내기)하기 전에 부른다.
     *
     * @throws BusinessException 작업이 없으면 {@code 404 C002}, 볼 수 없으면 대상 규칙의 {@code 403}
     *                           (캔버스 기준은 {@code K001}, 관리자 전용·규칙 없음은 {@code A004})
     */
    public void requireView(Long jobId, Long userId, boolean admin) {
        JobType jobType = jobService.typeOf(jobId);
        JobAccessPolicy policy = policies.get(jobType);
        if (policy == null) {
            log.warn("조회 권한 규칙이 없는 작업 종류라 거절한다: jobId={}, jobType={}", jobId, jobType);
            throw new BusinessException(ErrorCode.ACCESS_DENIED);
        }
        policy.requireView(jobId, userId, admin);
    }
}
