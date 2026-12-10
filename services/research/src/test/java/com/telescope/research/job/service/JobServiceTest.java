package com.telescope.research.job.service;

import com.telescope.common.test.TestcontainersConfig;
import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.infra.python.AiCallFailedException;
import com.telescope.research.infra.python.AiCallRejectedException;
import com.telescope.research.infra.python.AiJobNotFoundException;
import com.telescope.research.infra.python.AiJobStatus;
import com.telescope.research.infra.python.AllowedDocument;
import com.telescope.research.infra.python.AnalysisRequest;
import com.telescope.research.infra.python.DataVersionRef;
import com.telescope.research.infra.python.DocumentPreparationRequest;
import com.telescope.research.infra.python.JobStartResponse;
import com.telescope.research.infra.python.JobStatusResponse;
import com.telescope.research.infra.python.PredictionRequest;
import com.telescope.research.infra.python.PythonAiClient;
import com.telescope.research.job.dto.JobResponse;
import com.telescope.research.job.entity.Job;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobOutboxRepository;
import org.mockito.Mockito;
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
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.transaction.support.TransactionTemplate;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.CyclicBarrier;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/**
 * 서비스가 트랜잭션 경계를 직접 다루므로(ai 호출은 트랜잭션 밖) 테스트 전체를 감싸는
 * 트랜잭션을 끄고, 실제로 커밋되는 상태에서 검증한다. ai 서비스는 고정 응답을 주는 가짜로 대신한다.
 */
@DataJpaTest(properties = {"app.job.result-save-max-attempts=3", "app.job.max-attempts=2",
        "app.job.transport.card-plan=kafka"})
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, JobService.class, JobTransports.class, JobServiceTest.TestBeans.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class JobServiceTest {

    private static final LocalDateTime NOW = LocalDateTime.of(2026, 11, 16, 9, 0);

    @Autowired
    JobRepository jobRepository;

    @Autowired
    JobOutboxRepository outboxRepository;

    @Autowired
    FakeAiClient aiClient;

    @Autowired
    JobService jobService;

    @Autowired
    FakeResultHandler resultHandler;

    @Autowired
    MutableClock clock;

    @BeforeEach
    void setUp() {
        aiClient.reset();
        resultHandler.reset();
        clock.reset();
    }

    @AfterEach
    void tearDown() {
        outboxRepository.deleteAll();   // job_outbox는 job을 참조하므로 먼저 지운다(취소 이벤트 행)
        jobRepository.deleteAll();
    }

    @Test
    void 만든_작업은_QUEUED이고_ai를_호출하지_않고_조회된다() {
        Job job = jobService.create(JobType.ANALYSIS);

        JobResponse response = jobService.getJob(job.getId());

        assertThat(response.status()).isEqualTo(JobStatus.QUEUED);
        assertThat(aiClient.calls.get()).isZero();
    }

    @Test
    void 시작하면_RUNNING이_되고_외부_작업_ID가_저장된다() {
        Job job = jobService.create(JobType.ANALYSIS);

        jobService.markStarted(job.getId(), "ext-1");

        Job saved = jobRepository.findById(job.getId()).orElseThrow();
        assertThat(saved.getStatus()).isEqualTo(JobStatus.RUNNING);
        assertThat(saved.getExternalJobId()).isEqualTo("ext-1");
        assertThat(saved.getStartedAt()).isEqualTo(NOW);
    }

    @Test
    void 시작하지_못하면_QUEUED에서_FAILED로_기록할_수_있다() {
        Job job = jobService.create(JobType.DOCUMENT_PREPARATION);

        jobService.markFailed(job.getId(), "ai 시작 요청 실패");

        JobResponse response = jobService.getJob(job.getId());
        assertThat(response.status()).isEqualTo(JobStatus.FAILED);
        assertThat(response.errorMessage()).isEqualTo("ai 시작 요청 실패");
    }

    @Test
    void ai가_SUCCEEDED를_알려_주면_조회_시_완료로_저장된다() {
        Long id = startedJob();
        aiClient.respond(AiJobStatus.SUCCEEDED, null);

        JobResponse response = jobService.getJob(id);

        assertThat(response.status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(response.finishedAt()).isEqualTo(NOW);
        assertThat(jobRepository.findById(id).orElseThrow().getStatus()).isEqualTo(JobStatus.SUCCEEDED);
    }

    @Test
    void ai가_준_실제_시작_종료_시각을_조회_시각_대신_남긴다() {
        Long id = startedJob();
        LocalDateTime aiStarted = NOW.plusSeconds(30);
        LocalDateTime aiFinished = NOW.plusSeconds(75);
        aiClient.response = new JobStatusResponse("ext-1", AiJobStatus.RUNNING, null, null, utc(aiStarted), null);

        // 접수할 때 넣은 시작 시각(NOW)을 ai가 실제로 시작한 시각으로 고친다
        assertThat(jobService.getJob(id).startedAt()).isEqualTo(aiStarted);

        aiClient.response = new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED, null, null, utc(aiStarted), utc(aiFinished));
        JobResponse done = jobService.getJob(id);

        // 조회한 시각(NOW)이 아니라 ai가 끝낸 시각이다. UTC로 받아 서버 시간대로 바꿔 남긴다
        assertThat(done.status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(done.startedAt()).isEqualTo(aiStarted);
        assertThat(done.finishedAt()).isEqualTo(aiFinished);
        Job saved = jobRepository.findById(id).orElseThrow();
        assertThat(saved.getStartedAt()).isEqualTo(aiStarted);
        assertThat(saved.getFinishedAt()).isEqualTo(aiFinished);
    }

    @Test
    void 상태_이벤트_SUCCEEDED는_결과를_저장하고_완료로_바꾼다() {
        Long id = startedJob();
        LocalDateTime started = NOW.plusSeconds(10);
        LocalDateTime finished = NOW.plusSeconds(40);

        jobService.applyStatusEvent(id, null, JobStatus.SUCCEEDED, null, Map.of("summary", "요약"), utc(started), utc(finished));

        JobResponse done = jobService.getJob(id);
        assertThat(done.status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(done.startedAt()).isEqualTo(started);
        assertThat(done.finishedAt()).isEqualTo(finished);
        assertThat(resultHandler.saved).containsExactly(Map.of("summary", "요약"));
    }

    @Test
    void 상태_이벤트_FAILED는_사유와_함께_실패로_바꾸고_결과를_저장하지_않는다() {
        Long id = startedJob();

        jobService.applyStatusEvent(id, null, JobStatus.FAILED, "검토 결과를 만들지 못했습니다.", null,
                utc(NOW.plusSeconds(5)), utc(NOW.plusSeconds(20)));

        JobResponse done = jobService.getJob(id);
        assertThat(done.status()).isEqualTo(JobStatus.FAILED);
        assertThat(done.errorMessage()).isEqualTo("검토 결과를 만들지 못했습니다.");
        assertThat(resultHandler.saved).isEmpty();
    }

    @Test
    void 끝난_작업에_상태_이벤트가_다시_와도_결과를_덮지_않는다() {
        Long id = startedJob();
        jobService.applyStatusEvent(id, null, JobStatus.SUCCEEDED, null, Map.of("n", 1), utc(NOW), utc(NOW.plusSeconds(1)));

        jobService.applyStatusEvent(id, null, JobStatus.SUCCEEDED, null, Map.of("n", 2), utc(NOW), utc(NOW.plusSeconds(1)));

        assertThat(jobService.getJob(id).status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(resultHandler.saved).containsExactly(Map.of("n", 1));   // 두 번째는 저장되지 않는다(멱등)
    }

    @Test
    void 같은_실행_번호의_RUNNING을_다시_받으면_시도_횟수를_올리지_않는다() {
        Long id = startedJob();

        jobService.applyStatusEvent(id, "a1", JobStatus.RUNNING, null, null, utc(NOW), null);
        jobService.applyStatusEvent(id, "a1", JobStatus.RUNNING, null, null, utc(NOW), null);   // 다시 받음
        jobService.applyStatusEvent(id, "a2", JobStatus.RUNNING, null, null, utc(NOW), null);   // 새 실행

        assertThat(jobRepository.findById(id).orElseThrow().getAttempts()).isEqualTo(2);
    }

    @Test
    void 예전_실행의_FAILED는_새_실행의_결과를_덮지_않는다() {
        Long id = startedJob();
        jobService.applyStatusEvent(id, "a1", JobStatus.RUNNING, null, null, utc(NOW), null);
        jobService.applyStatusEvent(id, "a2", JobStatus.RUNNING, null, null, utc(NOW), null);   // 새 실행 시작

        // 예전 실행(a1)의 FAILED는 현재 실행(a2)이 아니므로 버린다(끝나지 않아 폴링을 타지 않게 repo로 직접 확인)
        jobService.applyStatusEvent(id, "a1", JobStatus.FAILED, "시간 초과", null, utc(NOW), utc(NOW.plusSeconds(1)));
        assertThat(jobRepository.findById(id).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);

        // 현재 실행(a2)의 SUCCEEDED는 반영한다
        jobService.applyStatusEvent(id, "a2", JobStatus.SUCCEEDED, null, Map.of("ok", true), utc(NOW), utc(NOW.plusSeconds(2)));
        assertThat(jobService.getJob(id).status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(resultHandler.saved).containsExactly(Map.of("ok", true));
    }

    @Test
    void 실행_횟수가_한도를_넘으면_독_메시지로_끝내고_취소를_아웃박스에_남긴다() {
        Long id = startedJob();   // app.job.max-attempts=2

        jobService.applyStatusEvent(id, "a1", JobStatus.RUNNING, null, null, utc(NOW), null);
        jobService.applyStatusEvent(id, "a2", JobStatus.RUNNING, null, null, utc(NOW), null);
        jobService.applyStatusEvent(id, "a3", JobStatus.RUNNING, null, null, utc(NOW), null);   // 한도 초과

        JobResponse done = jobService.getJob(id);
        assertThat(done.status()).isEqualTo(JobStatus.FAILED);
        assertThat(done.errorMessage()).isEqualTo(JobService.POISON_MESSAGE);
        assertThat(outboxRepository.findAll())
                .anySatisfy(row -> assertThat(row.getTopic()).isEqualTo("telescope.job.cancelled"));
    }

    @Test
    void Kafka_작업은_조회할_때_ai에_묻지_않고_저장된_상태를_돌려준다() {
        Job job = jobService.create(JobType.CARD_PLAN);   // card-plan은 kafka 전송

        JobResponse response = jobService.getJob(job.getId());

        assertThat(response.status()).isEqualTo(JobStatus.QUEUED);
        assertThat(aiClient.calls.get()).isZero();   // HTTP로 묻지 않는다
    }

    @Test
    void 진행_중인_Kafka_작업은_주기_갱신이_끝내지_않고_ai에도_묻지_않는다() {
        Job job = jobService.create(JobType.CARD_PLAN);
        jobService.applyStatusEvent(job.getId(), "a1", JobStatus.RUNNING, null, null, utc(NOW), null);   // RUNNING = 진행 중

        // staleAfter를 0으로 줘도 RUNNING인 Kafka 작업은 답한 것으로 보아 끝내지 않는다
        jobService.reconcileUnfinished(10, Duration.ZERO);
        jobService.reconcileUnfinished(10, Duration.ZERO);

        assertThat(jobRepository.findById(job.getId()).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);
        assertThat(aiClient.calls.get()).isZero();   // Kafka 작업은 HTTP로 묻지 않는다
    }

    @Test
    void QUEUED인_채_RUNNING이_오지_않는_Kafka_작업은_staleAfter_뒤_끝낸다() {
        Job job = jobService.create(JobType.CARD_PLAN);   // QUEUED, RUNNING 안 옴(소비자 멈춤 등)

        jobService.reconcileUnfinished(10, Duration.ofMinutes(30));   // 처음 닿지 못한 시각 기록
        clock.advance(Duration.ofMinutes(31));
        jobService.reconcileUnfinished(10, Duration.ofMinutes(30));   // staleAfter 지남 → 끝냄

        JobResponse done = jobService.getJob(job.getId());
        assertThat(done.status()).isEqualTo(JobStatus.FAILED);
        assertThat(done.errorMessage()).isEqualTo(JobService.STALE_MESSAGE);
        assertThat(aiClient.calls.get()).isZero();
        // 멈춘 작업으로 끝낼 때 취소 이벤트도 남겨 뒤늦게 발행·실행되는 요청을 job-shell이 건너뛰게 한다(#816)
        assertThat(outboxRepository.findAll())
                .anySatisfy(row -> assertThat(row.getTopic()).isEqualTo("telescope.job.cancelled"));
    }

    @Test
    void ai가_실패한_시각도_남긴다() {
        Long id = startedJob();
        aiClient.response = new JobStatusResponse("ext-1", AiJobStatus.FAILED, null, "근거 부족",
                utc(NOW.plusSeconds(5)), utc(NOW.plusSeconds(9)));

        JobResponse response = jobService.getJob(id);

        assertThat(response.status()).isEqualTo(JobStatus.FAILED);
        assertThat(response.startedAt()).isEqualTo(NOW.plusSeconds(5));
        assertThat(response.finishedAt()).isEqualTo(NOW.plusSeconds(9));
    }

    @Test
    void ai가_FAILED를_알려_주면_사유와_함께_저장된다() {
        Long id = startedJob();
        aiClient.respond(AiJobStatus.FAILED, "근거 부족");

        JobResponse response = jobService.getJob(id);

        assertThat(response.status()).isEqualTo(JobStatus.FAILED);
        assertThat(response.errorMessage()).isEqualTo("근거 부족");
    }

    @Test
    void ai가_RUNNING이면_상태는_그대로이고_매번_다시_물어본다() {
        Long id = startedJob();
        aiClient.respond(AiJobStatus.RUNNING, null);

        jobService.getJob(id);
        JobResponse response = jobService.getJob(id);

        assertThat(response.status()).isEqualTo(JobStatus.RUNNING);
        assertThat(aiClient.calls.get()).isEqualTo(2);
    }

    @Test
    void 종료된_작업은_ai를_다시_호출하지_않는다() {
        Long id = startedJob();
        aiClient.respond(AiJobStatus.SUCCEEDED, null);
        jobService.getJob(id);

        jobService.getJob(id);
        jobService.getJob(id);

        assertThat(aiClient.calls.get()).isEqualTo(1);
    }

    @Test
    void ai에_없는_작업이면_FAILED로_기록한다() {
        Long id = startedJob();
        aiClient.error = new AiJobNotFoundException("ext-1");

        JobResponse response = jobService.getJob(id);

        assertThat(response.status()).isEqualTo(JobStatus.FAILED);
        assertThat(response.errorMessage()).isNotBlank();
    }

    @Test
    void ai_호출이_일시적으로_실패하면_상태를_바꾸지_않는다() {
        Long id = startedJob();
        aiClient.error = new IllegalStateException("connection refused");

        JobResponse response = jobService.getJob(id);

        assertThat(response.status()).isEqualTo(JobStatus.RUNNING);
        assertThat(jobRepository.findById(id).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);
    }

    @Test
    void 없는_작업을_조회하면_404용_예외가_난다() {
        assertThatThrownBy(() -> jobService.getJob(999_999L))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.RESOURCE_NOT_FOUND));
    }

    @Test
    void 같은_작업을_동시에_조회해도_먼저_종료된_상태가_유지된다() throws Exception {
        Long id = startedJob();
        // 두 요청이 같은 순간 서로 다른 종료 결과를 받는 상황. 잠금이 없으면 나중 커밋이 앞선 결과를 덮어쓴다.
        aiClient.barrier = new CyclicBarrier(2);
        aiClient.sequence = List.of(
                new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED, null, null),
                new JobStatusResponse("ext-1", AiJobStatus.FAILED, null, "늦게 온 실패"));

        ExecutorService pool = Executors.newFixedThreadPool(2);
        try {
            Future<JobResponse> first = pool.submit(() -> jobService.getJob(id));
            Future<JobResponse> second = pool.submit(() -> jobService.getJob(id));
            JobResponse firstResult = first.get(10, TimeUnit.SECONDS);
            JobResponse secondResult = second.get(10, TimeUnit.SECONDS);

            JobResponse saved = JobResponse.from(jobRepository.findById(id).orElseThrow());
            assertThat(firstResult).isEqualTo(saved);
            assertThat(secondResult).isEqualTo(saved);
        } finally {
            pool.shutdownNow();
        }
    }

    @Test
    void 결과를_저장한_뒤에_완료로_확정한다() {
        Long id = startedJob();
        aiClient.response = new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED, Map.of("summary", "요약"), null);

        JobResponse response = jobService.getJob(id);

        assertThat(response.status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(resultHandler.saved).containsExactly(Map.of("summary", "요약"));
    }

    @Test
    void 저장_전_준비는_트랜잭션_밖에서_돌고_그_결과가_저장되며_실패하면_다음_조회에서_다시_한다() {
        Long id = startedJob();
        aiClient.response = new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED, Map.of("summary", "요약"), null);
        resultHandler.preparing = true;
        resultHandler.prepareFailuresLeft.set(1);

        JobResponse first = jobService.getJob(id);
        assertThat(first.status()).isEqualTo(JobStatus.RUNNING);  // 준비 실패는 저장 실패와 같이 다음 조회에서 다시
        assertThat(jobRepository.findById(id).orElseThrow().getResultSaveFailures()).isEqualTo(1);
        assertThat(resultHandler.saved).isEmpty();

        JobResponse second = jobService.getJob(id);
        assertThat(second.status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(resultHandler.saved).containsExactly(Map.of("prepared", Map.of("summary", "요약")));
        assertThat(resultHandler.preparedInTransaction).containsOnly(false);  // 행 잠금 트랜잭션 밖
    }

    @Test
    void 결과_저장이_실패하면_완료하지_않고_다음_조회에서_다시_시도한다() {
        Long id = startedJob();
        aiClient.response = new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED, Map.of("summary", "요약"), null);
        resultHandler.failuresLeft.set(1);

        JobResponse first = jobService.getJob(id);
        assertThat(first.status()).isEqualTo(JobStatus.RUNNING);
        assertThat(jobRepository.findById(id).orElseThrow().getResultSaveFailures()).isEqualTo(1);
        assertThat(resultHandler.saved).isEmpty();

        JobResponse second = jobService.getJob(id);
        assertThat(second.status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(resultHandler.saved).containsExactly(Map.of("summary", "요약"));
        assertThat(aiClient.calls.get()).isEqualTo(2);
    }

    @Test
    void 결과_저장이_실패하면_처리기가_쓴_내용도_함께_되돌린다() {
        Long id = startedJob();
        long before = jobRepository.count();
        aiClient.respond(AiJobStatus.SUCCEEDED, null);
        resultHandler.failuresLeft.set(1);
        resultHandler.writeBeforeFailing = true;

        jobService.getJob(id);

        assertThat(jobRepository.count()).isEqualTo(before);
    }

    @Test
    void 결과_저장이_한도만큼_실패하면_FAILED로_끝낸다() {
        Long id = startedJob();
        aiClient.respond(AiJobStatus.SUCCEEDED, null);
        resultHandler.failuresLeft.set(10);

        jobService.getJob(id);
        jobService.getJob(id);
        JobResponse third = jobService.getJob(id);

        assertThat(third.status()).isEqualTo(JobStatus.FAILED);
        assertThat(third.errorMessage()).isEqualTo(JobService.RESULT_SAVE_FAILED_MESSAGE);
        // 끝났으므로 더 묻지 않는다
        jobService.getJob(id);
        assertThat(aiClient.calls.get()).isEqualTo(3);
    }

    @Test
    void 처리기가_없는_작업_종류는_결과를_저장하지_않고_완료한다() {
        Job job = jobService.create(JobType.DOCUMENT_PREPARATION);
        jobService.markStarted(job.getId(), "ext-1");
        aiClient.respond(AiJobStatus.SUCCEEDED, null);

        assertThat(jobService.getJob(job.getId()).status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(resultHandler.saved).isEmpty();
    }

    @Test
    void 같은_작업이_동시에_완료돼도_결과는_한_번만_저장된다() throws Exception {
        Long id = startedJob();
        aiClient.barrier = new CyclicBarrier(2);
        aiClient.response = new JobStatusResponse("ext-1", AiJobStatus.SUCCEEDED, Map.of("n", 1), null);

        ExecutorService pool = Executors.newFixedThreadPool(2);
        try {
            Future<JobResponse> first = pool.submit(() -> jobService.getJob(id));
            Future<JobResponse> second = pool.submit(() -> jobService.getJob(id));
            assertThat(first.get(10, TimeUnit.SECONDS).status()).isEqualTo(JobStatus.SUCCEEDED);
            assertThat(second.get(10, TimeUnit.SECONDS).status()).isEqualTo(JobStatus.SUCCEEDED);
        } finally {
            pool.shutdownNow();
        }
        assertThat(resultHandler.saved).hasSize(1);
    }

    @Test
    void 같은_작업_종류의_처리기가_둘이면_만들_수_없다() {
        FakeResultHandler a = new FakeResultHandler(null);
        FakeResultHandler b = new FakeResultHandler(null);

        assertThatThrownBy(() -> new JobService(jobRepository, null, null, aiClient, null, null, List.of(a, b), 3, 3))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("ANALYSIS");
    }

    @Test
    void 재시도_한도는_1_이상이어야_한다() {
        assertThatThrownBy(() -> new JobService(jobRepository, null, null, aiClient, null, null, List.of(), 0, 3))
                .isInstanceOf(IllegalStateException.class);
    }

    @Test
    void 시작_요청을_보내면_접수_번호와_함께_RUNNING이_되고_저장한_요청은_지운다() {
        Long id = queuedAnalysis(analysisRequest());

        JobResponse response = jobService.send(id);

        assertThat(response.status()).isEqualTo(JobStatus.RUNNING);
        Job saved = jobRepository.findById(id).orElseThrow();
        assertThat(saved.getExternalJobId()).isEqualTo("ext-start");
        assertThat(saved.getStartRequest()).isNull();
        assertThat(aiClient.startRequests).containsExactly(analysisRequest());
    }

    @Test
    void ai가_응답하며_거절하면_사유와_함께_FAILED로_끝내고_다시_보내지_않는다() {
        Long id = queuedAnalysis(analysisRequest());
        aiClient.startError = new AiCallRejectedException("ai 서비스가 아직 지원하지 않는 작업입니다.");

        JobResponse response = jobService.send(id);
        jobService.getJob(id);

        assertThat(response.status()).isEqualTo(JobStatus.FAILED);
        assertThat(response.errorMessage()).isEqualTo("ai 서비스가 아직 지원하지 않는 작업입니다.");
        assertThat(jobRepository.findById(id).orElseThrow().getStartRequest()).isNull();
        assertThat(aiClient.startRequests).hasSize(1);
    }

    @Test
    void 응답을_받지_못하면_QUEUED로_두고_다음_조회_때_같은_요청을_다시_보낸다() {
        Long id = queuedAnalysis(analysisRequest());
        aiClient.startError = new AiCallFailedException("ai 서비스에 작업을 시작하지 못했습니다.");

        JobResponse first = jobService.send(id);

        assertThat(first.status()).isEqualTo(JobStatus.QUEUED);
        assertThat(jobRepository.findById(id).orElseThrow().awaitsResend()).isTrue();

        aiClient.startError = null;
        aiClient.respond(AiJobStatus.RUNNING, null);
        JobResponse polled = jobService.getJob(id);

        assertThat(polled.status()).isEqualTo(JobStatus.RUNNING);
        assertThat(jobRepository.findById(id).orElseThrow().getExternalJobId()).isEqualTo("ext-start");
        // 다시 보낸 요청은 저장한 것 그대로다(다시 조립하지 않음)
        assertThat(aiClient.startRequests).containsExactly(analysisRequest(), analysisRequest());
    }

    @Test
    void 저장한_요청을_읽지_못하면_ai를_부르지_않고_FAILED로_끝낸다() {
        // 배포로 요청 형식이 바뀌어(필드 타입 변경) 예전에 저장한 JSON을 읽지 못하는 경우.
        // 모르는 필드는 Jackson 3 기본값이 무시라 읽기 실패가 아니다
        Job job = jobService.create(JobType.ANALYSIS);
        Job saved = jobRepository.findById(job.getId()).orElseThrow();
        saved.queueStartRequest("{\"analysisRunId\":{\"was\":\"object\"},\"asOfDate\":\"not-a-date\"}");
        jobRepository.save(saved);

        JobResponse response = jobService.getJob(job.getId());

        assertThat(response.status()).isEqualTo(JobStatus.FAILED);
        assertThat(response.errorMessage()).isEqualTo(JobService.START_REQUEST_UNREADABLE_MESSAGE);
        assertThat(aiClient.startRequests).isEmpty();
        assertThat(jobRepository.findById(job.getId()).orElseThrow().getStartRequest()).isNull();
    }

    @Test
    void 이미_접수된_작업은_다시_보내지_않는다() {
        Long id = queuedAnalysis(analysisRequest());
        jobService.send(id);

        jobService.send(id);

        assertThat(aiClient.startRequests).hasSize(1);
    }

    @Test
    void 같은_작업을_동시에_다시_보내도_한_번만_시작으로_기록된다() throws Exception {
        Long id = queuedAnalysis(analysisRequest());
        aiClient.startBarrier = new CyclicBarrier(2);
        aiClient.respond(AiJobStatus.RUNNING, null);
        ExecutorService pool = Executors.newFixedThreadPool(2);
        try {
            Future<JobResponse> a = pool.submit(() -> jobService.getJob(id));
            Future<JobResponse> b = pool.submit(() -> jobService.getJob(id));

            assertThat(a.get(10, TimeUnit.SECONDS).status()).isEqualTo(JobStatus.RUNNING);
            assertThat(b.get(10, TimeUnit.SECONDS).status()).isEqualTo(JobStatus.RUNNING);
        } finally {
            pool.shutdownNow();
        }
        // 두 요청 모두 ai에 갔지만 ai가 같은 번호를 돌려주고, 먼저 저장한 쪽만 시작으로 기록한다
        assertThat(aiClient.startRequests).hasSize(2);
        assertThat(jobRepository.findById(id).orElseThrow().getExternalJobId()).isEqualTo("ext-start");
    }

    @Test
    void 분석_질문_생성이_아니거나_요청_형식이_다르면_요청을_둘_수_없다() {
        Job doc = jobService.create(JobType.DOCUMENT_PREPARATION);
        Job analysis = jobService.create(JobType.ANALYSIS);

        assertThatThrownBy(() -> jobService.queueStartRequest(doc.getId(), analysisRequest()))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> jobService.queueStartRequest(analysis.getId(),
                new PredictionRequest("p1", "12", LocalDate.of(2026, 3, 31), null, List.of(), Map.of())))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void 이미_시작한_작업에는_요청을_둘_수_없다() {
        Long id = startedJob();

        assertThatThrownBy(() -> jobService.queueStartRequest(id, analysisRequest()))
                .isInstanceOf(BusinessException.class)
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.JOB_INVALID_TRANSITION);
    }

    /** 분석 작업을 만들고 같은 트랜잭션처럼 시작 요청을 저장한다(아직 보내지 않음). */
    private Long queuedAnalysis(AnalysisRequest request) {
        Job job = jobService.create(JobType.ANALYSIS);
        jobService.queueStartRequest(job.getId(), request);
        return job.getId();
    }

    /** 계약 2.14 모양의 분석 요청. 카드·연결·허용 문서가 있어 다시 읽었을 때 같은지 볼 수 있다. */
    private static AnalysisRequest analysisRequest() {
        return new AnalysisRequest("12", LocalDate.of(2026, 3, 31), "설비투자 위주로",
                new DataVersionRef(3L, "duckdb/finance-7.duckdb", null),
                List.of(new AllowedDocument("17", "41", AllowedDocument.Role.EVIDENCE, "SKT", LocalDate.of(2026, 2, 10), null)),
                new AnalysisRequest.CanvasSnapshot(5L, 120L, "2026년 1분기",
                        List.of(Map.of("id", "c1", "kind", "table", "tableId", "SKT_2026Q1_is", "rows", List.of(3, 5))),
                        List.of(Map.of("id", "l1", "source", "m1", "target", "c1"))));
    }

    // ---- 주기 갱신(#590) ----

    private static final Duration STALE = Duration.ofHours(1);

    @Test
    void 조회하지_않은_작업도_주기_갱신으로_결과가_저장되고_완료된다() {
        Long id = startedJob();
        aiClient.respond(AiJobStatus.SUCCEEDED, null);

        JobService.ReconcileResult result = jobService.reconcileUnfinished(50, STALE);

        assertThat(result).isEqualTo(new JobService.ReconcileResult(1, 0));
        assertThat(jobRepository.findById(id).orElseThrow().getStatus()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(resultHandler.saved).hasSize(1);
        // 이미 끝난 작업은 다음 주기에 다시 보지 않는다
        assertThat(jobService.reconcileUnfinished(50, STALE).checked()).isZero();
    }

    @Test
    void 주기_갱신과_화면_조회가_겹쳐도_결과는_한_번만_저장된다() {
        Long id = startedJob();
        aiClient.respond(AiJobStatus.SUCCEEDED, null);

        jobService.getJob(id);
        jobService.reconcileUnfinished(50, STALE);

        assertThat(resultHandler.saved).hasSize(1);
    }

    @Test
    void 재무_데이터_적재는_주기_갱신에서_빼고_센다() {
        Job sync = jobService.create(JobType.DATA_SYNC);
        jobService.markStarted(sync.getId(), "ext-sync");
        aiClient.respond(AiJobStatus.SUCCEEDED, null);

        assertThat(jobService.reconcileUnfinished(50, STALE).checked()).isZero();
        assertThat(aiClient.calls.get()).isZero();
        assertThat(jobRepository.findById(sync.getId()).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);
    }

    @Test
    void 한_번에_정한_수만큼_오래된_작업부터_본다() {
        Long first = startedJob();
        Long second = startedJob();
        startedJob();
        aiClient.respond(AiJobStatus.SUCCEEDED, null);

        assertThat(jobService.reconcileUnfinished(2, STALE).checked()).isEqualTo(2);
        assertThat(jobRepository.findById(first).orElseThrow().getStatus()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(jobRepository.findById(second).orElseThrow().getStatus()).isEqualTo(JobStatus.SUCCEEDED);
    }

    @Test
    void 앞쪽_작업이_계속_진행_중이어도_다음_주기에_뒤_작업을_본다() {
        startedJob("ext-a");
        startedJob("ext-b");
        Long third = startedJob("ext-c");
        aiClient.byExternalId.put("ext-a", new JobStatusResponse("ext-a", AiJobStatus.RUNNING, null, null));
        aiClient.byExternalId.put("ext-b", new JobStatusResponse("ext-b", AiJobStatus.RUNNING, null, null));
        aiClient.byExternalId.put("ext-c", new JobStatusResponse("ext-c", AiJobStatus.SUCCEEDED, null, null));

        assertThat(jobService.reconcileUnfinished(2, STALE).checked()).isEqualTo(2);
        assertThat(jobRepository.findById(third).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);

        // 다음 주기는 지난번 마지막 작업 다음부터 본다
        assertThat(jobService.reconcileUnfinished(2, STALE).checked()).isEqualTo(1);
        assertThat(jobRepository.findById(third).orElseThrow().getStatus()).isEqualTo(JobStatus.SUCCEEDED);
        // 끝까지 봤으면 처음으로 돌아간다
        assertThat(jobService.reconcileUnfinished(2, STALE).checked()).isEqualTo(2);
    }

    @Test
    void ai가_진행_중이라고_답하면_오래돼도_끝내지_않는다() {
        Long id = startedJob();
        aiClient.respond(AiJobStatus.RUNNING, null);

        jobService.reconcileUnfinished(50, STALE);
        clock.advance(Duration.ofHours(3));

        assertThat(jobService.reconcileUnfinished(50, STALE).expired()).isZero();
        // ai가 실행 시간 상한으로 직접 끝낸다. research가 먼저 끝내면 ai 결과를 버리게 된다(A10)
        assertThat(jobRepository.findById(id).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);
    }

    @Test
    void ai에_연속으로_오래_닿지_못한_작업은_사유와_함께_실패로_끝낸다() {
        Long id = startedJob();
        aiClient.error = new IllegalStateException("연결 실패");

        assertThat(jobService.reconcileUnfinished(50, STALE).expired()).isZero();
        clock.advance(Duration.ofMinutes(61));
        JobService.ReconcileResult result = jobService.reconcileUnfinished(50, STALE);

        assertThat(result).isEqualTo(new JobService.ReconcileResult(1, 1));
        Job saved = jobRepository.findById(id).orElseThrow();
        assertThat(saved.getStatus()).isEqualTo(JobStatus.FAILED);
        assertThat(saved.getErrorMessage()).isEqualTo(JobService.STALE_MESSAGE);
        assertThat(saved.getFinishedAt()).isEqualTo(NOW.plusMinutes(61));
    }

    @Test
    void ai에_닿지_못한_시간이_기준보다_짧으면_그대로_둔다() {
        Long id = startedJob();
        aiClient.error = new IllegalStateException("연결 실패");

        jobService.reconcileUnfinished(50, STALE);
        clock.advance(Duration.ofMinutes(59));

        assertThat(jobService.reconcileUnfinished(50, STALE).expired()).isZero();
        assertThat(jobRepository.findById(id).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);
    }

    @Test
    void 그_사이_화면_조회가_ai_응답을_받으면_처음부터_다시_잰다() {
        Long id = startedJob();
        aiClient.error = new IllegalStateException("연결 실패");
        jobService.reconcileUnfinished(50, STALE);
        clock.advance(Duration.ofMinutes(50));

        // 화면 조회가 ai 응답을 받는다(주기 갱신이 실패한 직후 성공하는 경쟁도 같은 길)
        aiClient.error = null;
        aiClient.respond(AiJobStatus.RUNNING, null);
        jobService.getJob(id);

        aiClient.error = new IllegalStateException("연결 실패");
        clock.advance(Duration.ofMinutes(20));
        assertThat(jobService.reconcileUnfinished(50, STALE).expired()).isZero();
        assertThat(jobRepository.findById(id).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);

        clock.advance(Duration.ofMinutes(61));
        assertThat(jobService.reconcileUnfinished(50, STALE).expired()).isEqualTo(1);
    }

    @Test
    void 접수_번호_없이_오래_남은_작업도_연속_미응답으로_끝낸다() {
        // 다시 보낼 수 없는 종류(자료 준비)가 시작 응답을 잃어 QUEUED로 남은 경우
        Job job = jobService.create(JobType.DOCUMENT_PREPARATION);

        jobService.reconcileUnfinished(50, STALE);
        clock.advance(Duration.ofMinutes(61));

        assertThat(jobService.reconcileUnfinished(50, STALE).expired()).isEqualTo(1);
        assertThat(aiClient.calls.get()).isZero();
        assertThat(jobRepository.findById(job.getId()).orElseThrow().getErrorMessage()).isEqualTo(JobService.STALE_MESSAGE);
    }

    private Long startedJob(String externalJobId) {
        Job job = jobService.create(JobType.ANALYSIS);
        jobService.markStarted(job.getId(), externalJobId);
        return job.getId();
    }

    private Long startedJob() {
        Job job = jobService.create(JobType.ANALYSIS);
        jobService.markStarted(job.getId(), "ext-1");
        return job.getId();
    }

    /** 서버 시간대의 시각을 ai가 보내는 모양(UTC, 시간대 표기)으로 바꾼다. */
    private static OffsetDateTime utc(LocalDateTime local) {
        return local.atZone(ZoneId.systemDefault()).toOffsetDateTime().withOffsetSameInstant(ZoneOffset.UTC);
    }

    /** 테스트에서 시간을 앞으로 보낼 수 있는 시계. 처음과 {@link #reset} 뒤에는 {@code NOW}다. */
    static class MutableClock extends Clock {

        private final ZoneId zone = ZoneId.systemDefault();
        private volatile Instant instant = NOW.atZone(zone).toInstant();

        void reset() {
            instant = NOW.atZone(zone).toInstant();
        }

        void advance(Duration duration) {
            instant = instant.plus(duration);
        }

        @Override
        public ZoneId getZone() {
            return zone;
        }

        @Override
        public Clock withZone(ZoneId zone) {
            return Clock.fixed(instant, zone);
        }

        @Override
        public Instant instant() {
            return instant;
        }
    }

    /** {@code @Transactional}이 적용되도록 서비스를 직접 만들지 않고 스프링 빈으로 등록한다. */
    @TestConfiguration
    static class TestBeans {

        @Bean
        FakeAiClient fakeAiClient() {
            return new FakeAiClient();
        }

        @Bean
        FakeResultHandler fakeResultHandler(JobRepository jobRepository) {
            return new FakeResultHandler(jobRepository);
        }

        @Bean
        MutableClock clock() {
            return new MutableClock();
        }

        @Bean
        TransactionTemplate transactionTemplate(PlatformTransactionManager transactionManager) {
            return new TransactionTemplate(transactionManager);
        }

        /** card-plan을 kafka 전송으로 두기 위한 발행기 대역(JobTransports가 kafka 종류에 발행기를 요구). */
        @Bean
        com.telescope.common.event.EventPublisher eventPublisher() {
            return Mockito.mock(com.telescope.common.event.EventPublisher.class);
        }
    }

    /**
     * 분석 작업의 결과 처리기 대역. 저장한 결과를 모으고, 정한 횟수만큼 실패한다.
     * {@code writeBeforeFailing}이면 실패하기 전에 DB에 한 줄을 써서, 실패 시 함께 되돌려지는지 확인한다.
     */
    static class FakeResultHandler implements JobResultHandler {

        final List<Object> saved = new CopyOnWriteArrayList<>();
        final AtomicInteger failuresLeft = new AtomicInteger();
        volatile boolean writeBeforeFailing;
        /** 저장 전 준비(#759)를 켜면 결과에 표시를 더해 돌려주고, 부른 때 트랜잭션이 있었는지 남긴다. */
        volatile boolean preparing;
        final AtomicInteger prepareFailuresLeft = new AtomicInteger();
        final List<Boolean> preparedInTransaction = new CopyOnWriteArrayList<>();
        private final JobRepository jobRepository;

        FakeResultHandler(JobRepository jobRepository) {
            this.jobRepository = jobRepository;
        }

        void reset() {
            saved.clear();
            failuresLeft.set(0);
            writeBeforeFailing = false;
            preparing = false;
            prepareFailuresLeft.set(0);
            preparedInTransaction.clear();
        }

        @Override
        public Object prepareResult(Long jobId, Object result) {
            if (!preparing) {
                return result;
            }
            preparedInTransaction.add(TransactionSynchronizationManager.isActualTransactionActive());
            if (prepareFailuresLeft.getAndUpdate(n -> Math.max(0, n - 1)) > 0) {
                throw new IllegalStateException("결과 준비 실패(테스트)");
            }
            return Map.of("prepared", result);
        }

        @Override
        public JobType jobType() {
            return JobType.ANALYSIS;
        }

        @Override
        public void saveResult(Long jobId, Object result) {
            if (failuresLeft.getAndUpdate(n -> Math.max(0, n - 1)) > 0) {
                if (writeBeforeFailing) {
                    jobRepository.saveAndFlush(Job.create(JobType.PREDICTION));
                }
                throw new IllegalStateException("결과 저장 실패(테스트)");
            }
            saved.add(result == null ? "null" : result);
        }
    }

    /** 응답을 직접 정하는 ai 서비스 대역. 작업 시작 계열은 이 테스트에서 쓰지 않는다. */
    static class FakeAiClient implements PythonAiClient {

        JobStatusResponse response;
        /** 접수 번호별 응답. 있으면 {@code response}·{@code sequence}보다 먼저 쓴다(주기 갱신 순환 테스트). */
        final Map<String, JobStatusResponse> byExternalId = new java.util.concurrent.ConcurrentHashMap<>();
        RuntimeException error;
        final AtomicInteger calls = new AtomicInteger();
        /** 값이 있으면 호출 순서대로 이 응답을 준다. */
        List<JobStatusResponse> sequence;
        /** 값이 있으면 모든 호출이 여기서 만나 동시에 응답을 받는다. */
        CyclicBarrier barrier;
        /** 시작 호출이 던질 예외. 없으면 접수 번호 {@code ext-start}를 돌려준다(같은 실행 번호면 같은 번호, 멱등). */
        RuntimeException startError;
        /** 시작 호출로 받은 요청. 다시 보낸 요청이 처음과 같은지 본다. */
        final List<Object> startRequests = new CopyOnWriteArrayList<>();
        /** 값이 있으면 시작 호출이 여기서 만나 동시에 응답을 받는다. */
        CyclicBarrier startBarrier;

        void reset() {
            byExternalId.clear();
            response = null;
            error = null;
            calls.set(0);
            sequence = null;
            barrier = null;
            startError = null;
            startRequests.clear();
            startBarrier = null;
        }

        private JobStartResponse start(Object request) {
            startRequests.add(request);
            if (startBarrier != null) {
                try {
                    startBarrier.await(5, TimeUnit.SECONDS);
                } catch (Exception e) {
                    throw new IllegalStateException(e);
                }
            }
            if (startError != null) {
                throw startError;
            }
            return new JobStartResponse("ext-start");
        }

        void respond(AiJobStatus status, String errorMessage) {
            this.response = new JobStatusResponse("ext-1", status, null, errorMessage);
        }

        @Override
        public JobStatusResponse getJobStatus(com.telescope.research.job.entity.JobType jobType, String jobId) {
            int order = calls.incrementAndGet();
            if (barrier != null) {
                try {
                    barrier.await(5, TimeUnit.SECONDS);
                } catch (Exception e) {
                    throw new IllegalStateException(e);
                }
            }
            if (error != null) {
                throw error;
            }
            if (byExternalId.containsKey(jobId)) {
                return byExternalId.get(jobId);
            }
            return sequence != null ? sequence.get(order - 1) : response;
        }

        @Override
        public JobStartResponse startDocumentPreparation(DocumentPreparationRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startAnalysis(AnalysisRequest request) {
            return start(request);
        }

        @Override
        public JobStartResponse startSummary(com.telescope.research.infra.python.SummaryRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startAnalystView(com.telescope.research.infra.python.AnalystViewRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startAnalystInsight(com.telescope.research.infra.python.AnalystInsightRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startReport(com.telescope.research.infra.python.ReportRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startEvaluation(com.telescope.research.infra.python.EvaluationRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override

        public JobStartResponse startCardPlan(com.telescope.research.infra.python.CardPlanRequest request) {

            throw new UnsupportedOperationException();

        }


        @Override
        public JobStartResponse startPrediction(PredictionRequest request) {
            return start(request);
        }

        @Override
        public JobStartResponse startDataSync(com.telescope.research.infra.python.DataSyncRequest request) {
            throw new UnsupportedOperationException();
        }
    }
}
