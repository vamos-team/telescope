package com.telescope.research.datasync.service;

import org.junit.jupiter.api.Test;
import org.springframework.scheduling.annotation.Scheduled;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatCode;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/** 스케줄러는 서비스를 부르기만 하고, 예외가 스케줄러 스레드로 올라가지 않게 막는다. 설정 이름도 확인한다. */
class DataSyncSchedulerTest {

    DataSyncService service = mock(DataSyncService.class);
    DataSyncReporter reporter = mock(DataSyncReporter.class);
    DataSyncScheduler scheduler = new DataSyncScheduler(service, reporter);

    @Test
    void 예약_시작은_요청자_없이_시작하고_실패해도_예외를_올리지_않는다() {
        when(service.start(null)).thenThrow(new IllegalStateException("ai 꺼짐"));

        assertThatCode(scheduler::startScheduled).doesNotThrowAnyException();
        verify(service).start(null);
    }

    @Test
    void 결과_확인은_끝나지_않은_작업을_확인하고_실패해도_예외를_올리지_않는다() {
        when(service.pollUnfinished()).thenThrow(new IllegalStateException("DB 끊김"));

        assertThatCode(scheduler::pollScheduled).doesNotThrowAnyException();
        verify(service).pollUnfinished();
    }

    @Test
    void 결과_확인_뒤에_끝난_실행을_알리고_확인이_실패해도_알린다() {
        when(service.pollUnfinished()).thenThrow(new IllegalStateException("DB 끊김"));

        scheduler.pollScheduled();

        verify(reporter).reportFinished();
    }

    @Test
    void 알림이_실패해도_예외를_올리지_않는다() {
        when(reporter.reportFinished()).thenThrow(new IllegalStateException("DB 끊김"));

        assertThatCode(scheduler::pollScheduled).doesNotThrowAnyException();
    }

    @Test
    void 기록_확인은_오늘_기록이_없는지_부르고_실패해도_예외를_올리지_않는다() throws Exception {
        scheduler.checkMissingScheduled();
        verify(reporter).reportMissingToday();

        when(reporter.reportMissingToday()).thenThrow(new IllegalStateException("DB 끊김"));
        assertThatCode(scheduler::checkMissingScheduled).doesNotThrowAnyException();

        Scheduled check = DataSyncScheduler.class.getMethod("checkMissingScheduled").getAnnotation(Scheduled.class);
        assertThat(check.cron()).isEqualTo("${app.datasync.check-cron:-}");
        assertThat(check.zone()).isEqualTo("Asia/Seoul");
    }

    @Test
    void 시작은_cron_설정을_서울_시간으로_쓰고_기본은_꺼져_있다() throws Exception {
        Scheduled start = DataSyncScheduler.class.getMethod("startScheduled").getAnnotation(Scheduled.class);
        assertThat(start.cron()).isEqualTo("${app.datasync.cron:-}");
        assertThat(start.zone()).isEqualTo("Asia/Seoul");
    }
}
