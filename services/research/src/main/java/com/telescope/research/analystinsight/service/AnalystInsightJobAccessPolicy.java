package com.telescope.research.analystinsight.service;

import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobAccessPolicy;
import org.springframework.stereotype.Component;

/**
 * 둘러보기 연간 애널리스트 Agent 작업의 상태는 로그인한 사용자 모두가 본다(#669). 공용 자료만 쓴 결과라 결과 조회와 같은 규칙이다.
 */
@Component
public class AnalystInsightJobAccessPolicy implements JobAccessPolicy {

    /** 연간 애널리스트 Agent 작업을 맡는다. */
    @Override
    public JobType jobType() {
        return JobType.ANALYST_INSIGHT;
    }

    /** 로그인한 사용자면 누구나 본다. 로그인 확인은 앞단(인증 필터)이 한다. */
    @Override
    public void requireView(Long jobId, Long userId, boolean admin) {
        // 공용 자료 결과라 더 확인하지 않는다
    }
}
