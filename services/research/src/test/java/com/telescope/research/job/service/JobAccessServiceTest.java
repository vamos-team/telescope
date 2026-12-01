package com.telescope.research.job.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.job.entity.JobType;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class JobAccessServiceTest {

    JobService jobService = mock(JobService.class);

    static JobAccessPolicy policy(JobType type) {
        JobAccessPolicy policy = mock(JobAccessPolicy.class);
        when(policy.jobType()).thenReturn(type);
        return policy;
    }

    @Test
    void 작업_종류의_규칙에_사용자와_관리자_여부를_넘긴다() {
        JobAccessPolicy documents = policy(JobType.DOCUMENT_PREPARATION);
        when(jobService.typeOf(3L)).thenReturn(JobType.DOCUMENT_PREPARATION);

        new JobAccessService(jobService, List.of(documents)).requireView(3L, 7L, true);

        verify(documents).requireView(3L, 7L, true);
    }

    @Test
    void 규칙이_없는_작업_종류는_거절한다() {
        when(jobService.typeOf(3L)).thenReturn(JobType.PREDICTION);
        JobAccessService service = new JobAccessService(jobService, List.of(policy(JobType.DATA_SYNC)));

        assertThatThrownBy(() -> service.requireView(3L, 7L, true))
                .isInstanceOf(BusinessException.class)
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.ACCESS_DENIED);
    }

    @Test
    void 없는_작업이면_작업_조회의_404를_그대로_낸다() {
        when(jobService.typeOf(3L)).thenThrow(new BusinessException(ErrorCode.RESOURCE_NOT_FOUND));
        JobAccessService service = new JobAccessService(jobService, List.of());

        assertThatThrownBy(() -> service.requireView(3L, 7L, false))
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
    }

    @Test
    void 같은_작업_종류의_규칙이_둘이면_만들_수_없다() {
        assertThatThrownBy(() -> new JobAccessService(jobService,
                List.of(policy(JobType.DATA_SYNC), policy(JobType.DATA_SYNC))))
                .isInstanceOf(IllegalStateException.class);
        Mockito.verifyNoInteractions(jobService);
    }
}
