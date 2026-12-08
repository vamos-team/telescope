package com.telescope.research.job.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.event.EventPublisher;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.job.entity.Job;
import com.telescope.research.job.entity.JobOutbox;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobOutboxRepository;
import com.telescope.research.job.repository.JobRepository;
import org.apache.kafka.common.KafkaException;
import org.apache.kafka.common.errors.RecordTooLargeException;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.context.annotation.Import;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.JsonNode;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.util.Optional;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

/**
 * 아웃박스 릴레이가 브로커 확인을 받은 행만 보낸 것으로 적고, 실패·시간 초과는 다음 주기에 다시 보내고,
 * 두 릴레이가 동시에 돌아도 같은 행을 한 번만 보내는지 실제 PostgreSQL(SKIP LOCKED)로 확인한다(#214).
 * 발행기는 가짜다. 실제 브로커로 보내는 것은 {@link JobOutboxRelayKafkaTest}가 본다.
 */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class JobOutboxRelayTest {

    private static final String CARD_PLAN_TOPIC = "telescope.job.card-plan-requested";
    private static final Clock CLOCK = Clock.fixed(Instant.parse("2026-12-08T00:00:00Z"), ZoneId.of("Asia/Seoul"));
    private static final LocalDateTime NOW = LocalDateTime.now(CLOCK);

    @Autowired
    JobRepository jobRepository;

    @Autowired
    JobOutboxRepository outboxRepository;

    @Autowired
    PlatformTransactionManager txManager;

    EventPublisher publisher = mock(EventPublisher.class);
    TransactionTemplate tx;
    JobOutboxRelay relay;

    @BeforeEach
    void setUp() {
        tx = new TransactionTemplate(txManager);
        relay = relay(Duration.ofSeconds(5));
    }

    @AfterEach
    void tearDown() {
        outboxRepository.deleteAll();
        jobRepository.deleteAll();
    }

    @Test
    void 브로커가_받은_행은_보낸_시각을_남기고_작업_번호를_키로_보낸다() {
        Long jobId = queued("{\"cardPlanRunId\":\"run-1\"}");
        when(publisher.publish(anyString(), anyString(), anyString(), anyInt(), any()))
                .thenReturn(CompletableFuture.completedFuture(null));

        int sent = relay.relayOnce();

        assertThat(sent).isEqualTo(1);
        JobOutbox row = row(jobId).orElseThrow();
        assertThat(row.getSentAt()).isEqualTo(NOW);
        verify(publisher).publish(eq("telescope.job.card-plan-requested"), eq(String.valueOf(jobId)),
                eq(JobOutboxRelay.EVENT_TYPE), eq(JobOutboxRelay.EVENT_VERSION),
                org.mockito.ArgumentMatchers.<Object>argThat(p -> ((JsonNode) p).get("cardPlanRunId").asString().equals("run-1")));
    }

    @Test
    void 보낸_행은_다시_보내지_않는다() {
        queued("{}");
        when(publisher.publish(anyString(), anyString(), anyString(), anyInt(), any()))
                .thenReturn(CompletableFuture.completedFuture(null));

        relay.relayOnce();
        int second = relay.relayOnce();

        assertThat(second).isZero();
        verify(publisher, times(1)).publish(anyString(), anyString(), anyString(), anyInt(), any());
    }

    @Test
    void 브로커가_거절하면_보내지_않은_채로_두고_다음_주기에_다시_보낸다() {
        Long jobId = queued("{}");
        when(publisher.publish(anyString(), anyString(), anyString(), anyInt(), any()))
                .thenReturn(CompletableFuture.failedFuture(new IllegalStateException("브로커 장애")))
                .thenReturn(CompletableFuture.completedFuture(null));

        int first = relay.relayOnce();
        JobOutbox afterFailure = row(jobId).orElseThrow();
        int second = relay.relayOnce();

        assertThat(first).isZero();
        assertThat(afterFailure.getSentAt()).isNull();
        assertThat(afterFailure.getPublishFailures()).isEqualTo(1);
        assertThat(second).isEqualTo(1);
        assertThat(row(jobId).orElseThrow().getSentAt()).isEqualTo(NOW);
    }

    @Test
    void 확인을_기다리는_시간을_넘기면_실패로_센다() {
        Long jobId = queued("{}");
        when(publisher.publish(anyString(), anyString(), anyString(), anyInt(), any())).thenReturn(new CompletableFuture<>());
        JobOutboxRelay quick = relay(Duration.ofMillis(200));

        int sent = quick.relayOnce();

        assertThat(sent).isZero();
        JobOutbox row = row(jobId).orElseThrow();
        assertThat(row.getSentAt()).isNull();
        assertThat(row.getPublishFailures()).isEqualTo(1);
    }

    @Test
    void 규약_위반은_다시_보내지_않고_작업을_실패로_끝내며_다른_행은_보낸다() {
        Long broken = queued("{}");
        Long ok = queued("{}");
        when(publisher.publish(anyString(), eq(String.valueOf(broken)), anyString(), anyInt(), any()))
                .thenThrow(new IllegalArgumentException("규약 위반"));
        when(publisher.publish(anyString(), eq(String.valueOf(ok)), anyString(), anyInt(), any()))
                .thenReturn(CompletableFuture.completedFuture(null));

        int sent = relay.relayOnce();
        int again = relay.relayOnce();

        assertThat(sent).isEqualTo(1);
        assertThat(again).isZero();
        JobOutbox discarded = row(broken).orElseThrow();
        assertThat(discarded.getDiscardedAt()).isEqualTo(NOW);
        assertThat(discarded.getSentAt()).isNull();
        Job failed = jobRepository.findById(broken).orElseThrow();
        assertThat(failed.getStatus()).isEqualTo(JobStatus.FAILED);
        assertThat(failed.getErrorMessage()).isEqualTo(JobOutboxRelay.UNSENDABLE_MESSAGE);
        assertThat(row(ok).orElseThrow().getSentAt()).isEqualTo(NOW);
        assertThat(jobRepository.findById(ok).orElseThrow().getStatus()).isEqualTo(JobStatus.QUEUED);
    }

    @Test
    void 브로커_상한을_넘는_요청은_버리고_작업을_사유와_함께_실패로_끝낸다() {
        Long jobId = queued("{}");
        // KafkaTemplate은 프로듀서 예외를 한 번 감싸 돌려준다
        when(publisher.publish(anyString(), anyString(), anyString(), anyInt(), any())).thenReturn(CompletableFuture.failedFuture(
                new KafkaException("보내기 실패", new RecordTooLargeException("1MB 초과"))));

        int sent = relay.relayOnce();

        assertThat(sent).isZero();
        assertThat(row(jobId).orElseThrow().getDiscardedAt()).isEqualTo(NOW);
        Job failed = jobRepository.findById(jobId).orElseThrow();
        assertThat(failed.getStatus()).isEqualTo(JobStatus.FAILED);
        assertThat(failed.getErrorMessage()).isEqualTo(JobOutboxRelay.TOO_LARGE_MESSAGE);
    }

    @Test
    void 이미_끝난_작업의_행을_버려도_작업_상태는_그대로다() {
        Long jobId = queued("{}");
        tx.executeWithoutResult(status -> jobRepository.findById(jobId).orElseThrow().fail("먼저 끝남", NOW));
        when(publisher.publish(anyString(), anyString(), anyString(), anyInt(), any())).thenReturn(
                CompletableFuture.failedFuture(new RecordTooLargeException("1MB 초과")));

        relay.relayOnce();

        assertThat(jobRepository.findById(jobId).orElseThrow().getErrorMessage()).isEqualTo("먼저 끝남");
    }

    @Test
    void 같은_작업이라도_토픽이_다르면_행을_따로_둔다() {
        Long jobId = queued("{}");

        tx.executeWithoutResult(status -> outboxRepository.save(JobOutbox.of(jobId, "telescope.job.cancelled", "{}")));

        assertThat(outboxRepository.count()).isEqualTo(2);
        assertThatThrownBy(() -> tx.executeWithoutResult(status ->
                outboxRepository.saveAndFlush(JobOutbox.of(jobId, CARD_PLAN_TOPIC, "{}"))))
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    @Test
    void 두_릴레이가_동시에_돌아도_같은_행을_한_번만_보낸다() throws Exception {
        queued("{}");
        CountDownLatch firstPublishing = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        when(publisher.publish(anyString(), anyString(), anyString(), anyInt(), any())).thenAnswer(inv -> {
            firstPublishing.countDown();
            // 첫 릴레이가 행을 잠근 채 브로커 확인을 기다리는 동안 두 번째 릴레이가 돈다
            return CompletableFuture.runAsync(() -> awaitQuietly(release));
        });
        ExecutorService pool = Executors.newSingleThreadExecutor();
        try {
            Future<Integer> first = pool.submit(relay::relayOnce);
            assertThat(firstPublishing.await(10, TimeUnit.SECONDS)).isTrue();

            int second = relay.relayOnce();
            release.countDown();

            assertThat(second).isZero();
            assertThat(first.get(10, TimeUnit.SECONDS)).isEqualTo(1);
            verify(publisher, times(1)).publish(anyString(), anyString(), anyString(), anyInt(), any());
        } finally {
            release.countDown();
            pool.shutdownNow();
        }
    }

    @Test
    void 보낼_행이_없으면_발행하지_않는다() {
        assertThat(relay.relayOnce()).isZero();

        verifyNoInteractions(publisher);
    }

    private JobOutboxRelay relay(Duration sendTimeout) {
        return new JobOutboxRelay(outboxRepository, jobRepository, publisher, tx, CLOCK, 20, sendTimeout);
    }

    /** 작업과 아웃박스 행을 한 트랜잭션에 만든다. */
    private Long queued(String payload) {
        return tx.execute(status -> {
            Job job = jobRepository.save(Job.create(JobType.CARD_PLAN));
            outboxRepository.save(JobOutbox.of(job.getId(), CARD_PLAN_TOPIC, payload));
            return job.getId();
        });
    }

    private Optional<JobOutbox> row(Long jobId) {
        return outboxRepository.findByJobIdAndTopic(jobId, CARD_PLAN_TOPIC);
    }

    private static void awaitQuietly(CountDownLatch latch) {
        try {
            latch.await(10, TimeUnit.SECONDS);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }
}
