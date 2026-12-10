package com.telescope.research.prediction.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.analysis.dto.AnalysisSource;
import com.telescope.research.analysis.entity.AnalysisRun;
import com.telescope.research.analysis.repository.AnalysisRunRepository;
import com.telescope.research.analysis.service.AnalysisService;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.AnalysisDocument;
import com.telescope.research.document.service.DocumentService;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.infra.canvas.CanvasSnapshotResponse;
import com.telescope.research.infra.python.AiCallRejectedException;
import com.telescope.research.infra.python.AiJobStatus;
import com.telescope.research.infra.python.AnalysisRequest;
import com.telescope.research.infra.python.DataSyncRequest;
import com.telescope.research.infra.python.DocumentPreparationRequest;
import com.telescope.research.infra.python.JobStartResponse;
import com.telescope.research.infra.python.JobStatusResponse;
import com.telescope.research.infra.python.PredictionRequest;
import com.telescope.research.infra.python.PythonAiClient;
import com.telescope.research.job.entity.Job;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobRepository;
import com.telescope.research.job.service.JobService;
import com.telescope.research.job.service.JobTransports;
import com.telescope.research.prediction.dto.PredictionStartResponse;
import com.telescope.research.prediction.entity.PredictionRun;
import com.telescope.research.prediction.repository.PredictionRunRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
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
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;

/**
 * 질문 생성 시작 순서(바탕 분석 → 편집 권한 → 검토 완료 → 주장 선별 → 실행·작업 저장 → ai 시작)와 거절.
 * 실제 PostgreSQL에 커밋되는 상태로 확인한다. canvas·ai는 가짜로, 분석·문서·적재 기능은 목으로 대신한다.
 */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, PredictionService.class, JobService.class, JobTransports.class,
        PredictionServiceTest.TestBeans.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class PredictionServiceTest {

    private static final AtomicLong IDS = new AtomicLong(7000);
    private static final LocalDate AS_OF = LocalDate.of(2026, 3, 31);
    private static final Map<String, Object> SUPPORTED = Map.of("id", "c1", "verdict", "충분",
            "evidence", List.of(Map.of("cite", "[SKT_2026Q1_is#r3c1]", "publishedDate", "2026-03-10")));
    private static final Map<String, Object> WEAK = Map.of("id", "c2", "verdict", "부족",
            "evidence", List.of(Map.of("cite", "[doc:41]", "publishedDate", "2026-02-10")));
    private static final Map<String, Object> EMPTIED = Map.of("id", "c3", "verdict", "충분", "evidence", List.of());

    @Autowired PredictionService predictionService;
    @Autowired PredictionRunRepository predictionRepository;
    @Autowired AnalysisRunRepository analysisRepository;
    @Autowired JobRepository jobRepository;
    @Autowired AnalysisService analysisService;
    @Autowired DocumentService documentService;
    @Autowired DataSyncService dataSyncService;
    @Autowired FakeCanvas canvas;
    @Autowired FakeAi ai;

    Long canvasId;
    Long editor;
    Long viewer;
    Long analysisId;

    @BeforeEach
    void setUp() {
        canvasId = IDS.incrementAndGet();
        editor = IDS.incrementAndGet();
        viewer = IDS.incrementAndGet();
        canvas.roles.clear();
        canvas.roles.put(editor, "edit");
        canvas.roles.put(viewer, "view");
        ai.reset();
        Mockito.reset(analysisService, documentService, dataSyncService);
        analysisId = analysisRepository.save(AnalysisRun.start(canvasId, 120L, "{\"cards\": []}", "[]", AS_OF, null,
                jobRepository.save(Job.create(JobType.ANALYSIS)).getId(), editor, null)).getId();
        source(JobStatus.SUCCEEDED, Map.of("overall", Map.of("verdict", "보통", "text", "총평"),
                "claims", List.of(SUPPORTED, WEAK, EMPTIED), "note", "정리 글"));
        when(documentService.analysisDocumentsOf(any())).thenReturn(List.of(
                new AnalysisDocument(17L, 41L, "SKT", LocalDate.of(2026, 2, 10), null)));
        when(dataSyncService.version(any())).thenReturn(Optional.empty());
    }

    @Test
    void 편집_권한자가_시작하면_근거가_충분한_주장만_분석과_같은_입력으로_보낸다() {
        PredictionStartResponse response = predictionService.start(editor, analysisId);

        PredictionRun run = predictionRepository.findById(response.predictionId()).orElseThrow();
        assertThat(run.getJobId()).isEqualTo(response.jobId());
        // 202를 받은 화면이 바로 폴링해도 작업 조회 권한(PredictionJobAccessPolicy)이 실행을 찾을 수 있다
        assertThat(predictionRepository.findByJobId(response.jobId())).map(PredictionRun::getId).contains(run.getId());
        assertThat(run.getAnalysisRunId()).isEqualTo(analysisId);
        assertThat(run.getAsOfDate()).isEqualTo(AS_OF);
        assertThat(run.getRequestedBy()).isEqualTo(editor);
        assertThat(run.getSelectedClaimIds()).isEqualTo("[\"c1\"]");
        assertThat(run.getResult()).isNull();

        PredictionRequest sent = ai.started;
        assertThat(sent.predictionRunId()).isEqualTo(run.getId().toString());
        assertThat(sent.analysisRunId()).isEqualTo(analysisId.toString());
        assertThat(sent.asOfDate()).isEqualTo(AS_OF);
        assertThat(sent.dataVersion()).isNull();
        assertThat(sent.allowedDocuments()).singleElement()
                .satisfies(d -> assertThat(d.documentVersionId()).isEqualTo("41"));
        // 정리 글·전체 평가·근거가 부족하거나 빠진 주장은 넘기지 않는다(A10)
        assertThat(sent.review()).containsOnlyKeys("claims");
        assertThat(sent.review().get("claims")).isEqualTo(List.of(SUPPORTED));

        Job job = jobRepository.findById(response.jobId()).orElseThrow();
        assertThat(job.getJobType()).isEqualTo(JobType.PREDICTION);
        assertThat(job.getStatus()).isEqualTo(JobStatus.RUNNING);
    }

    @Test
    void 보기_권한이면_K002이고_아무것도_만들지_않는다() {
        assertThatThrownBy(() -> predictionService.start(viewer, analysisId))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_EDIT_DENIED);
        assertThat(predictionRepository.findByAnalysisRunIdOrderByIdDesc(analysisId)).isEmpty();
        assertThat(ai.started).isNull();
    }

    @Test
    void 검토가_끝나지_않았으면_P002() {
        source(JobStatus.RUNNING, null);

        assertThatThrownBy(() -> predictionService.start(editor, analysisId))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.PREDICTION_ANALYSIS_NOT_DONE);
        assertThat(predictionRepository.findByAnalysisRunIdOrderByIdDesc(analysisId)).isEmpty();
    }

    @Test
    void 근거가_충분한_주장이_없으면_P001이고_전체_결과로_되돌리지_않는다() {
        source(JobStatus.SUCCEEDED, Map.of("claims", List.of(WEAK, EMPTIED), "note", "정리 글"));

        assertThatThrownBy(() -> predictionService.start(editor, analysisId))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.PREDICTION_NO_SUPPORTED_CLAIM);
        assertThat(predictionRepository.findByAnalysisRunIdOrderByIdDesc(analysisId)).isEmpty();
        assertThat(ai.started).isNull();
    }

    @Test
    void ai가_거절하면_실행은_남고_작업은_그_사유로_실패한다() {
        ai.startError = new AiCallRejectedException("요청 형식이 올바르지 않습니다.");

        PredictionStartResponse response = predictionService.start(editor, analysisId);

        assertThat(predictionRepository.findById(response.predictionId())).isPresent();
        Job job = jobRepository.findById(response.jobId()).orElseThrow();
        assertThat(job.getStatus()).isEqualTo(JobStatus.FAILED);
        assertThat(job.getErrorMessage()).isEqualTo("요청 형식이 올바르지 않습니다.");
    }

    @Test
    void 끝나지_않은_질문_생성이_있으면_새로_만들지_않고_그_작업을_돌려준다() {
        PredictionStartResponse first = predictionService.start(editor, analysisId);
        ai.started = null;

        PredictionStartResponse again = predictionService.start(editor, analysisId);

        assertThat(again).isEqualTo(first);
        assertThat(predictionRepository.findByAnalysisRunIdOrderByIdDesc(analysisId)).hasSize(1);
        assertThat(ai.started).isNull();
    }

    @Test
    void 앞선_질문_생성이_끝났으면_새로_만든다() {
        ai.startError = new AiCallRejectedException("거절");
        PredictionStartResponse failed = predictionService.start(editor, analysisId);
        ai.startError = null;

        PredictionStartResponse next = predictionService.start(editor, analysisId);

        assertThat(next.jobId()).isNotEqualTo(failed.jobId());
        assertThat(predictionRepository.findByAnalysisRunIdOrderByIdDesc(analysisId)).hasSize(2);
    }

    @Test
    void 같은_분석에_동시에_시작해도_실행은_하나만_만든다() throws Exception {
        java.util.concurrent.CyclicBarrier barrier = new java.util.concurrent.CyclicBarrier(2);
        java.util.concurrent.ExecutorService pool = java.util.concurrent.Executors.newFixedThreadPool(2);
        try {
            java.util.concurrent.Callable<PredictionStartResponse> start = () -> {
                barrier.await();
                return predictionService.start(editor, analysisId);
            };
            var a = pool.submit(start);
            var b = pool.submit(start);

            assertThat(a.get()).isEqualTo(b.get());
            assertThat(predictionRepository.findByAnalysisRunIdOrderByIdDesc(analysisId)).hasSize(1);
        } finally {
            pool.shutdownNow();
        }
    }

    @Test
    void 재무_데이터_판이_있으면_분석에_저장된_판을_다시_싣는다() {
        DataVersion version = DataVersion.activeOf(1L, "duckdb/finance-7.duckdb", null);
        org.springframework.test.util.ReflectionTestUtils.setField(version, "id", 3L);
        when(analysisService.source(analysisId)).thenReturn(new AnalysisSource(analysisId, canvasId, JobStatus.SUCCEEDED,
                AS_OF, 3L, List.of(41L), Map.of("claims", List.of(SUPPORTED))));
        when(dataSyncService.version(3L)).thenReturn(Optional.of(version));

        predictionService.start(editor, analysisId);

        Mockito.verify(dataSyncService).version(3L);
        assertThat(ai.started.dataVersion().id()).isEqualTo(3L);
        assertThat(ai.started.dataVersion().duckdbPath()).isEqualTo("duckdb/finance-7.duckdb");
    }

    private void source(JobStatus status, Map<String, Object> review) {
        when(analysisService.source(analysisId)).thenReturn(
                new AnalysisSource(analysisId, canvasId, status, AS_OF, null, List.of(41L), review));
    }

    @TestConfiguration
    static class TestBeans {

        @Bean
        Clock clock() {
            return Clock.systemDefaultZone();
        }

        @Bean
        TransactionTemplate transactionTemplate(PlatformTransactionManager transactionManager) {
            return new TransactionTemplate(transactionManager);
        }

        @Bean
        FakeCanvas fakeCanvas() {
            return new FakeCanvas();
        }

        @Bean
        FakeAi fakeAi() {
            return new FakeAi();
        }

        @Bean
        AnalysisService analysisService() {
            return Mockito.mock(AnalysisService.class);
        }

        @Bean
        DocumentService documentService() {
            return Mockito.mock(DocumentService.class);
        }

        @Bean
        DataSyncService dataSyncService() {
            return Mockito.mock(DataSyncService.class);
        }
    }

    /** 권한을 정할 수 있는 canvas 서비스 대역. */
    static class FakeCanvas implements CanvasClient {
        final Map<Long, String> roles = new ConcurrentHashMap<>();

        @Override
        public void requireView(Long canvasId, Long userId) {
            if (!roles.containsKey(userId)) {
                throw new BusinessException(ErrorCode.CANVAS_ACCESS_DENIED);
            }
        }

        @Override
        public void requireEdit(Long canvasId, Long userId) {
            requireView(canvasId, userId);
            if ("view".equals(roles.get(userId))) {
                throw new BusinessException(ErrorCode.CANVAS_EDIT_DENIED);
            }
        }

        @Override
        public CanvasSnapshotResponse snapshot(Long canvasId, Long userId) {
            throw new UnsupportedOperationException("질문 생성은 캔버스 상태를 읽지 않는다");
        }
    }

    /** 시작 요청을 기록하고 실패를 정할 수 있는 ai 서비스 대역. */
    static class FakeAi implements PythonAiClient {
        volatile PredictionRequest started;
        volatile RuntimeException startError;

        void reset() {
            started = null;
            startError = null;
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
            started = request;
            if (startError != null) {
                throw startError;
            }
            return new JobStartResponse("ext-p");
        }

        @Override
        public JobStartResponse startAnalysis(AnalysisRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startDocumentPreparation(DocumentPreparationRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startDataSync(DataSyncRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStatusResponse getJobStatus(JobType jobType, String jobId) {
            return new JobStatusResponse(jobId, AiJobStatus.RUNNING, null, null);
        }
    }
}
