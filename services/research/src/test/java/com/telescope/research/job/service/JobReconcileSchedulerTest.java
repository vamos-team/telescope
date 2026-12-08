package com.telescope.research.job.service;

import org.junit.jupiter.api.Test;

import java.time.Duration;

import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class JobReconcileSchedulerTest {

    @Test
    void 설정한_수와_시간으로_주기_갱신을_부른다() {
        JobService jobService = mock(JobService.class);
        when(jobService.reconcileUnfinished(anyInt(), any())).thenReturn(new JobService.ReconcileResult(0, 0));

        new JobReconcileScheduler(jobService, 20, Duration.ofMinutes(30)).reconcileScheduled();

        verify(jobService).reconcileUnfinished(20, Duration.ofMinutes(30));
    }

    @Test
    void 갱신이_실패해도_스케줄러_스레드로_올리지_않는다() {
        JobService jobService = mock(JobService.class);
        when(jobService.reconcileUnfinished(anyInt(), any())).thenThrow(new IllegalStateException("DB 연결 실패"));

        assertThatCode(() -> new JobReconcileScheduler(jobService, 50, Duration.ofHours(1)).reconcileScheduled())
                .doesNotThrowAnyException();
    }

    @Test
    void 잘못된_설정이면_뜰_때_실패한다() {
        JobService jobService = mock(JobService.class);

        assertThatThrownBy(() -> new JobReconcileScheduler(jobService, 0, Duration.ofHours(1)))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new JobReconcileScheduler(jobService, 50, Duration.ZERO))
                .isInstanceOf(IllegalArgumentException.class);
    }
}
