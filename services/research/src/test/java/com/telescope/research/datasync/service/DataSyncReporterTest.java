package com.telescope.research.datasync.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.datasync.dto.DataSyncRunResponse;
import com.telescope.research.datasync.entity.DataSyncRun;
import com.telescope.research.datasync.repository.DataSyncRunRepository;
import com.telescope.research.infra.slack.SlackMessage;
import com.telescope.research.infra.slack.SlackNotifier;
import com.telescope.research.job.entity.Job;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobRepository;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;

import java.time.Clock;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/**
 * 끝났지만 알리지 않은 실행만 한 번씩 슬랙으로 보내는지. 실제 PostgreSQL의 조회·표시 갱신을 쓰고 슬랙은 가짜로 대신한다.
 */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, DataSyncReporter.class, DataSyncReporterTest.TestBeans.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class DataSyncReporterTest {

    @Autowired DataSyncReporter reporter;
    @Autowired DataSyncRunRepository runRepository;
    @Autowired JobRepository jobRepository;
    @Autowired JdbcTemplate jdbc;
    @Autowired TransactionTemplate tx;
    @Autowired RecordingSlack slack;
    @MockitoBean DataSyncService dataSyncService;

    @BeforeEach
    @AfterEach
    void clean() {
        slack.reset();
        jdbc.update("delete from app.data_sync_run");
        jdbc.update("delete from app.job where job_type = 'DATA_SYNC'");
    }

    DataSyncRun runWith(JobStatus status) {
        return tx.execute(s -> {
            Job job = jobRepository.save(Job.create(JobType.DATA_SYNC));
            jdbc.update("update app.job set status = ? where id = ?", status.name(), job.getId());
            DataSyncRun run = runRepository.save(DataSyncRun.dartXbrl(job.getId(), null));
            jdbc.update("update app.data_sync_run set report = '{\"documentTypes\":{\"IR\":2}}'::jsonb where id = ?", run.getId());
            return run;
        });
    }

    LocalDateTime notifiedAt(DataSyncRun run) {
        return jdbc.queryForObject("select notified_at from app.data_sync_run where id = ?", LocalDateTime.class, run.getId());
    }

    @Test
    void 끝난_실행만_보내고_표시를_남겨_다시_보내지_않는다() {
        DataSyncRun succeeded = runWith(JobStatus.SUCCEEDED);
        DataSyncRun failed = runWith(JobStatus.FAILED);
        DataSyncRun running = runWith(JobStatus.RUNNING);
        when(dataSyncService.describe(any())).thenAnswer(inv -> response(((DataSyncRun) inv.getArgument(0)).getId()));

        assertThat(reporter.reportFinished()).isEqualTo(2);
        assertThat(slack.sent).hasSize(2).allSatisfy(t -> assertThat(t).contains("받은 공용 문서: 2건"));
        assertThat(notifiedAt(succeeded)).isNotNull();
        assertThat(notifiedAt(failed)).isNotNull();
        assertThat(notifiedAt(running)).isNull();

        assertThat(reporter.reportFinished()).isZero();
        assertThat(slack.sent).hasSize(2);
    }

    @Test
    void 이미_알린_실행은_보내지_않는다() {
        DataSyncRun done = runWith(JobStatus.SUCCEEDED);
        jdbc.update("update app.data_sync_run set notified_at = now() where id = ?", done.getId());

        assertThat(reporter.reportFinished()).isZero();
        assertThat(slack.sent).isEmpty();
    }

    @Test
    void 보내지_못하면_표시를_되돌려_다음_확인_때_다시_보낸다() {
        DataSyncRun run = runWith(JobStatus.SUCCEEDED);
        when(dataSyncService.describe(any())).thenReturn(response(run.getId()));
        slack.failNext = true;

        assertThat(reporter.reportFinished()).isZero();
        assertThat(notifiedAt(run)).isNull();

        assertThat(reporter.reportFinished()).isEqualTo(1);
        assertThat(notifiedAt(run)).isNotNull();
        assertThat(slack.sent).hasSize(1);
    }

    @Test
    void 다른_서버가_먼저_가져간_실행은_보내지_않는다() {
        DataSyncRunRepository repository = mock(DataSyncRunRepository.class);
        DataSyncRun run = runWith(JobStatus.SUCCEEDED);
        when(repository.findUnnotified(any())).thenReturn(List.of(run));
        when(repository.claimNotification(eq(run.getId()), any())).thenReturn(0);
        DataSyncReporter racing = new DataSyncReporter(repository, dataSyncService, slack, tx, Clock.systemDefaultZone());

        assertThat(racing.reportFinished()).isZero();
        assertThat(slack.sent).isEmpty();
    }

    @Test
    void 오늘_실행_기록이_없으면_기록_없음을_알린다() {
        DataSyncRun old = runWith(JobStatus.SUCCEEDED);
        jdbc.update("update app.data_sync_run set created_at = created_at - interval '1 day' where id = ?", old.getId());

        assertThat(reporter.reportMissingToday()).isTrue();

        assertThat(slack.sent).singleElement().satisfies(t -> assertThat(t)
                .startsWith("[데이터 적재] 오늘(").contains("예약 적재가 실행된 기록이 없습니다").contains("마지막 실행: #" + old.getId()));
        assertThat(slack.blocks.getFirst()).hasSize(3);
    }

    @Test
    void 실행_기록이_하나도_없어도_알린다() {
        assertThat(reporter.reportMissingToday()).isTrue();

        assertThat(slack.sent).singleElement().satisfies(t -> assertThat(t).endsWith("마지막 실행: 없음"));
    }

    @Test
    void 오늘_실행이_있으면_끝났든_진행_중이든_알리지_않는다() {
        runWith(JobStatus.RUNNING);

        assertThat(reporter.reportMissingToday()).isFalse();
        assertThat(slack.sent).isEmpty();
    }

    @Test
    void 기록_없음_알림이_실패해도_예외를_올리지_않는다() {
        slack.failNext = true;

        assertThat(reporter.reportMissingToday()).isFalse();
    }

    static DataSyncRunResponse response(Long id) {
        return new DataSyncRunResponse(id, "dart_xbrl", null, LocalDateTime.of(2026, 12, 9, 3, 0), 1L, JobStatus.SUCCEEDED,
                LocalDateTime.of(2026, 12, 9, 3, 0), LocalDateTime.of(2026, 12, 9, 3, 5), null, null, false, null, false);
    }

    static class RecordingSlack implements SlackNotifier {
        final List<String> sent = new ArrayList<>();
        final List<List<java.util.Map<String, Object>>> blocks = new ArrayList<>();
        boolean failNext;

        @Override
        public void send(SlackMessage message) {
            if (failNext) {
                failNext = false;
                throw new IllegalStateException("슬랙 전송 실패");
            }
            sent.add(message.text());
            blocks.add(message.blocks());
        }

        void reset() {
            sent.clear();
            blocks.clear();
            failNext = false;
        }
    }

    @TestConfiguration
    static class TestBeans {
        @Bean
        Clock clock() {
            return Clock.system(ZoneId.of("Asia/Seoul"));
        }

        @Bean
        TransactionTemplate transactionTemplate(PlatformTransactionManager transactionManager) {
            return new TransactionTemplate(transactionManager);
        }

        @Bean
        RecordingSlack recordingSlack() {
            return new RecordingSlack();
        }
    }
}
