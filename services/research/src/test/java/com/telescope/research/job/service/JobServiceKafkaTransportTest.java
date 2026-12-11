package com.telescope.research.job.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.event.EventPublisher;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.infra.python.AnalysisRequest;
import com.telescope.research.infra.python.AiJobStatus;
import com.telescope.research.infra.python.CardPlanRequest;
import com.telescope.research.infra.python.DocumentPreparationRequest;
import com.telescope.research.infra.python.JobStartResponse;
import com.telescope.research.infra.python.JobStatusResponse;
import com.telescope.research.infra.python.PythonAiClient;
import com.telescope.research.job.dto.JobResponse;
import com.telescope.research.job.entity.Job;
import com.telescope.research.job.entity.JobOutbox;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobOutboxRepository;
import com.telescope.research.job.repository.JobRepository;
import org.junit.jupiter.api.AfterEach;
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
import org.springframework.transaction.support.TransactionTemplate;

import java.time.Clock;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.reset;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.mockito.Mockito.verifyNoInteractions;

/**
 * Kafka로 보내는 종류(#214)는 시작 요청을 아웃박스에 쓰고 ai를 부르지 않는지 확인한다. 카드 구성·자료 준비(#861)는 Kafka로,
 * 분석은 HTTP로 둔다.
 * 실제 발행은 {@link JobOutboxRelayTest}가 본다.
 */
@DataJpaTest(properties = {"app.job.transport.card-plan=kafka", "app.job.transport.document-preparation=kafka"})
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, JobService.class, JobTransports.class,
        JobServiceKafkaTransportTest.TestBeans.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class JobServiceKafkaTransportTest {

    private static final String CARD_PLAN_TOPIC = "telescope.job.card-plan-requested";

    @Autowired
    JobService jobService;

    @Autowired
    JobRepository jobRepository;

    @Autowired
    JobOutboxRepository outboxRepository;

    @Autowired
    PythonAiClient aiClient;

    @Autowired
    TransactionTemplate tx;

    @AfterEach
    void tearDown() {
        outboxRepository.deleteAll();
        jobRepository.deleteAll();
        reset(aiClient);
    }

    @Test
    void Kafka로_보내는_종류는_아웃박스에_요청을_쓰고_ai를_부르지_않는다() {
        Long jobId = queued(JobType.CARD_PLAN, cardPlanRequest());

        JobResponse sent = jobService.send(jobId);

        JobOutbox row = outboxRepository.findByJobIdAndTopic(jobId, CARD_PLAN_TOPIC).orElseThrow();
        assertThat(row.getTopic()).isEqualTo("telescope.job.card-plan-requested");
        // JSONB는 키 순서·공백을 바꿔 저장하므로 요청 형식으로 다시 읽어 비교한다
        assertThat(StartRequestJson.read(row.getPayload(), CardPlanRequest.class)).isEqualTo(cardPlanRequest());
        assertThat(row.getSentAt()).isNull();
        // HTTP 다시 보내기용 요청은 두지 않는다. 두면 조회 때 HTTP로도 나간다
        Job job = jobRepository.findById(jobId).orElseThrow();
        assertThat(job.getStartRequest()).isNull();
        assertThat(job.awaitsResend()).isFalse();
        assertThat(sent.status()).isEqualTo(JobStatus.QUEUED);
        verifyNoInteractions(aiClient);
    }

    @Test
    void 자료_준비를_Kafka로_두면_자료_준비_토픽의_아웃박스에_요청을_쓴다() {
        Long jobId = queued(JobType.DOCUMENT_PREPARATION, preparationRequest());

        JobResponse sent = jobService.send(jobId);

        JobOutbox row = outboxRepository.findByJobIdAndTopic(jobId, "telescope.job.document-preparation-requested")
                .orElseThrow();
        assertThat(StartRequestJson.read(row.getPayload(), DocumentPreparationRequest.class)).isEqualTo(preparationRequest());
        assertThat(jobRepository.findById(jobId).orElseThrow().getStartRequest()).isNull();
        assertThat(sent.status()).isEqualTo(JobStatus.QUEUED);
        verifyNoInteractions(aiClient);
    }

    @Test
    void Kafka로_바꾸기_전에_HTTP로_시작한_작업은_바꾼_뒤에도_HTTP로_상태를_묻는다() {
        // 전환 전 HTTP로 시작해 접수 번호를 받은 자료 준비(#861). 설정은 이미 kafka다
        Long jobId = jobService.create(JobType.DOCUMENT_PREPARATION).getId();
        jobService.markStarted(jobId, "ext-9");
        when(aiClient.getJobStatus(JobType.DOCUMENT_PREPARATION, "ext-9"))
                .thenReturn(new JobStatusResponse("ext-9", AiJobStatus.FAILED, null, "준비 실패"));

        JobResponse response = jobService.getJob(jobId);

        assertThat(response.status()).isEqualTo(JobStatus.FAILED);
        assertThat(response.errorMessage()).isEqualTo("준비 실패");
        verify(aiClient).getJobStatus(JobType.DOCUMENT_PREPARATION, "ext-9");
    }

    @Test
    void Kafka로_바꾸기_전에_HTTP로_보내지_못한_요청은_바꾼_뒤에도_HTTP로_다시_보낸다() {
        // 전환 전 HTTP로 요청을 저장했지만 응답을 못 받아 QUEUED로 남은 자료 준비(#861)
        Long jobId = tx.execute(status -> {
            Job job = jobService.create(JobType.DOCUMENT_PREPARATION);
            jobRepository.findById(job.getId()).orElseThrow().queueStartRequest(StartRequestJson.write(preparationRequest()));
            return job.getId();
        });
        when(aiClient.startDocumentPreparation(preparationRequest())).thenReturn(new JobStartResponse("ext-10"));
        when(aiClient.getJobStatus(JobType.DOCUMENT_PREPARATION, "ext-10"))
                .thenReturn(new JobStatusResponse("ext-10", AiJobStatus.RUNNING, null, null));

        JobResponse response = jobService.getJob(jobId);

        assertThat(response.status()).isEqualTo(JobStatus.RUNNING);
        assertThat(jobRepository.findById(jobId).orElseThrow().getExternalJobId()).isEqualTo("ext-10");
        assertThat(outboxRepository.count()).isZero();
    }

    @Test
    void Kafka로_보내는_작업을_조회해도_ai를_부르지_않는다() {
        Long jobId = queued(JobType.CARD_PLAN, cardPlanRequest());

        JobResponse response = jobService.getJob(jobId);

        assertThat(response.status()).isEqualTo(JobStatus.QUEUED);
        verifyNoInteractions(aiClient);
    }

    @Test
    void HTTP로_보내는_종류는_지금처럼_작업에_요청을_둔다() {
        Long jobId = tx.execute(status -> {
            Long id = jobService.create(JobType.ANALYSIS).getId();
            jobService.queueStartRequest(id, analysisRequest());
            return id;
        });

        assertThat(outboxRepository.count()).isZero();
        assertThat(jobRepository.findById(jobId).orElseThrow().awaitsResend()).isTrue();
    }

    @Test
    void 대상_저장이_되돌려지면_아웃박스_행도_남지_않는다() {
        assertThatThrownBy(() -> tx.executeWithoutResult(status -> {
            Long id = jobService.create(JobType.CARD_PLAN).getId();
            jobService.queueStartRequest(id, cardPlanRequest());
            throw new IllegalStateException("대상 저장 실패");
        })).isInstanceOf(IllegalStateException.class);

        assertThat(outboxRepository.count()).isZero();
        assertThat(jobRepository.count()).isZero();
    }

    @Test
    void 이미_끝난_작업에는_아웃박스_요청을_쓰지_않는다() {
        Long jobId = jobService.create(JobType.CARD_PLAN).getId();
        jobService.markFailed(jobId, "시작 전 실패");

        assertThatThrownBy(() -> jobService.queueStartRequest(jobId, cardPlanRequest()))
                .isInstanceOf(BusinessException.class)
                .extracting(e -> ((BusinessException) e).getErrorCode())
                .isEqualTo(ErrorCode.JOB_INVALID_TRANSITION);
        assertThat(outboxRepository.count()).isZero();
    }

    /** 대상 저장과 같은 트랜잭션에서 작업을 만들고 요청을 둔다(호출하는 도메인 서비스와 같은 순서). */
    private Long queued(JobType type, Object request) {
        return tx.execute(status -> {
            Long id = jobService.create(type).getId();
            jobService.queueStartRequest(id, request);
            return id;
        });
    }

    private static CardPlanRequest cardPlanRequest() {
        return new CardPlanRequest("run-1", LocalDate.of(2026, 9, 30), "매출 카드", null, List.of(), canvas());
    }

    private static DocumentPreparationRequest preparationRequest() {
        return new DocumentPreparationRequest("11", "21", "uploads/a.pdf", "2026 예산서", LocalDate.of(2026, 6, 30));
    }

    private static AnalysisRequest analysisRequest() {
        return new AnalysisRequest("run-2", LocalDate.of(2026, 9, 30), "검토 기준", null, List.of(), canvas());
    }

    private static AnalysisRequest.CanvasSnapshot canvas() {
        return new AnalysisRequest.CanvasSnapshot(1L, 0L, "2026Q3", List.<Map<String, Object>>of(), List.<Map<String, Object>>of());
    }

    @TestConfiguration
    static class TestBeans {

        @Bean
        PythonAiClient aiClient() {
            return mock(PythonAiClient.class);
        }

        /** Kafka로 두려면 발행기가 있어야 기동한다(JobTransports 확인). 이 테스트는 발행하지 않는다. */
        @Bean
        EventPublisher eventPublisher() {
            return mock(EventPublisher.class);
        }

        @Bean
        TransactionTemplate transactionTemplate(PlatformTransactionManager txManager) {
            return new TransactionTemplate(txManager);
        }

        @Bean
        Clock clock() {
            return Clock.fixed(Instant.parse("2026-12-08T00:00:00Z"), ZoneId.of("Asia/Seoul"));
        }
    }
}
