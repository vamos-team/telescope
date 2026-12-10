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
import com.telescope.research.datasync.repository.DataVersionRepository;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.infra.canvas.CanvasSnapshotResponse;
import com.telescope.research.infra.python.AiCallRejectedException;
import com.telescope.research.infra.python.AiJobStatus;
import com.telescope.research.infra.python.AnalysisRequest;
import com.telescope.research.infra.python.CardPlanRequest;
import com.telescope.research.infra.python.DataSyncRequest;
import com.telescope.research.infra.python.DocumentPreparationRequest;
import com.telescope.research.infra.python.EvaluationRequest;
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
import com.telescope.research.prediction.dto.EvaluationStartResponse;
import com.telescope.research.prediction.entity.EvaluationRun;
import com.telescope.research.prediction.entity.EvaluationWindow;
import com.telescope.research.prediction.entity.PredictionRun;
import com.telescope.research.prediction.repository.EvaluationRunRepository;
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
import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.when;

/**
 * 예측 평가 시작(바탕 분석 → 편집 권한 → 성공한 질문 생성 → 평가 기간 → 실행·작업 저장 → ai 시작)과 거절, 결과 저장·조회·작업 권한.
 * 실제 PostgreSQL(V32 포함)에 커밋되는 상태로 확인한다. canvas·ai는 가짜로, 분석·적재 기능은 목으로 대신한다.
 */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, EvaluationService.class, EvaluationResultHandler.class,
        EvaluationQueryService.class, EvaluationJobAccessPolicy.class, PredictionQueryService.class, JobService.class, JobTransports.class,
        EvaluationServiceTest.TestBeans.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class EvaluationServiceTest {

    private static final AtomicLong IDS = new AtomicLong(9000);
    private static final LocalDate AS_OF = LocalDate.of(2026, 3, 31);
    /** 테스트의 오늘. 2Q26 평가 기간(2026-07-01 ~ 09-30) 중이다. */
    private static final LocalDate TODAY = LocalDate.of(2026, 8, 20);
    private static final LocalDateTime NOW = LocalDateTime.of(2026, 8, 20, 10, 0);
    private static final Map<String, Object> C1 = Map.of("id", "c1", "text", "감가상각비 증가", "verdict", "충분",
            "evidence", List.of(Map.of("cite", "[SKT_2026Q1_is#r3c1]", "publishedDate", "2026-03-10")));
    private static final Map<String, Object> C2 = Map.of("id", "c2", "text", "배당", "verdict", "충분",
            "evidence", List.of(Map.of("cite", "[doc:41]", "publishedDate", "2026-02-10")));
    private static final String PREDICTION_RESULT = """
            {"schemaVersion": 1, "report": null,
             "questions": [{"id": "q1", "q": "감가상각비 증가 폭은?", "cite": ["[SKT_2026Q1_is#r3c1]"]},
                           {"id": "q2", "q": "배당 정책은?", "cite": ["[doc:41]"]}],
             "assumptions": [{"id": "a1", "tag": "da", "name": "감가상각비", "period": "2026Q1", "value": 1}],
             "meta": {"signals": {"missingInputs": []}}}""";

    private static final String EMPTY_EVALUATION = """
            {"schemaVersion": 1, "target": {}, "reports": [], "issues": [], "matches": [], "missed": [], "checks": [],
             "precision": null, "recall": null}""";

    @Autowired EvaluationService evaluationService;
    @Autowired EvaluationResultHandler resultHandler;
    @Autowired EvaluationQueryService queryService;
    @Autowired EvaluationJobAccessPolicy accessPolicy;
    @Autowired EvaluationRunRepository evaluationRepository;
    @Autowired PredictionRunRepository predictionRepository;
    @Autowired AnalysisRunRepository analysisRepository;
    @Autowired JobRepository jobRepository;
    @Autowired AnalysisService analysisService;
    @Autowired DataSyncService dataSyncService;
    @Autowired FakeCanvas canvas;
    @Autowired FakeAi ai;
    @Autowired TransactionTemplate tx;
    @Autowired DataVersionRepository dataVersionRepository;
    @Autowired org.springframework.jdbc.core.JdbcTemplate jdbc;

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
        Mockito.reset(analysisService, dataSyncService);
        analysisId = analysisRepository.save(AnalysisRun.start(canvasId, 120L, "{\"cards\": []}", "[]", AS_OF, null,
                jobRepository.save(Job.create(JobType.ANALYSIS)).getId(), editor, null)).getId();
        when(analysisService.source(analysisId)).thenReturn(new AnalysisSource(analysisId, canvasId, JobStatus.SUCCEEDED,
                AS_OF, null, List.of(41L), Map.of("claims", List.of(C1, C2), "note", "정리 글")));
        when(analysisService.canvasIdOf(analysisId)).thenReturn(canvasId);
        when(dataSyncService.activeVersion()).thenReturn(Optional.empty());
    }

    @Test
    void 편집_권한자가_시작하면_가장_최근_성공한_질문과_그때_넘긴_주장을_평가_기간과_함께_보낸다() {
        prediction(JobStatus.SUCCEEDED, "{\"schemaVersion\": 1, \"questions\": [{\"id\": \"q1\", \"q\": \"예전 질문\"}]}", "[\"c1\", \"c2\"]");
        PredictionRun latest = prediction(JobStatus.SUCCEEDED, PREDICTION_RESULT, "[\"c1\"]");
        prediction(JobStatus.FAILED, null, "[\"c1\"]");

        EvaluationStartResponse response = evaluationService.start(editor, analysisId);

        EvaluationRun run = evaluationRepository.findById(response.evaluationId()).orElseThrow();
        assertThat(evaluationRepository.findByJobId(response.jobId())).map(EvaluationRun::getId).contains(run.getId());
        assertThat(run.getAnalysisRunId()).isEqualTo(analysisId);
        assertThat(run.getPredictionRunId()).isEqualTo(latest.getId());
        assertThat(run.window()).isEqualTo(new EvaluationWindow("2026Q2", LocalDate.of(2026, 7, 1),
                LocalDate.of(2026, 9, 30), TODAY));
        assertThat(run.getRequestedBy()).isEqualTo(editor);
        assertThat(run.getResult()).isNull();

        EvaluationRequest sent = ai.started;
        assertThat(sent.evaluationRunId()).isEqualTo(run.getId().toString());
        assertThat(sent.predictionRunId()).isEqualTo(latest.getId().toString());
        assertThat(sent.asOfDate()).isEqualTo(TODAY);
        assertThat(sent.predictionAsOfDate()).isEqualTo(AS_OF);
        assertThat(sent.window()).isEqualTo(new EvaluationRequest.Window("2026Q2", LocalDate.of(2026, 7, 1),
                LocalDate.of(2026, 9, 30)));
        assertThat(sent.dataVersion()).isNull();
        assertThat(sent.prediction().get("questions")).asInstanceOf(org.assertj.core.api.InstanceOfAssertFactories.LIST)
                .hasSize(2);
        // 질문 생성에 넘긴 주장만(c2는 이 실행에 넘기지 않았다), 정리 글은 빼고
        assertThat(sent.review()).isEqualTo(Map.of("claims", List.of(C1)));

        Job job = jobRepository.findById(response.jobId()).orElseThrow();
        assertThat(job.getJobType()).isEqualTo(JobType.EVALUATION);
        assertThat(job.getStatus()).isEqualTo(JobStatus.RUNNING);
        // 요청은 job-shell 계약(EvaluationJobRequest) 모양으로 나간다(작업에 저장하는 StartRequestJson과 같은 변환):
        // 날짜는 ISO 문자열, 기간은 from·to
        assertThat(tools.jackson.databind.json.JsonMapper.builder().build().writeValueAsString(sent)).contains("\"asOfDate\":\"2026-08-20\"", "\"predictionAsOfDate\":\"2026-03-31\"",
                "\"window\":{\"quarter\":\"2026Q2\",\"from\":\"2026-07-01\",\"to\":\"2026-09-30\"}");
    }

    @Test
    void 활성_판이_있으면_지금의_판을_싣는다() {
        prediction(JobStatus.SUCCEEDED, PREDICTION_RESULT, "[\"c1\"]");
        Long syncJob = jdbc.queryForObject(
                "insert into app.job (job_type, status) values ('DATA_SYNC', 'SUCCEEDED') returning id", Long.class);
        Long syncRun = jdbc.queryForObject(
                "insert into app.data_sync_run (source, job_id) values ('dart_xbrl', ?) returning id", Long.class, syncJob);
        DataVersion version = dataVersionRepository.saveAndFlush(
                DataVersion.activeOf(syncRun, "duckdb/finance-9.duckdb", "bge-m3@abc"));
        when(dataSyncService.activeVersion()).thenReturn(Optional.of(version));

        EvaluationStartResponse response = evaluationService.start(editor, analysisId);

        assertThat(ai.started.dataVersion().id()).isEqualTo(version.getId());
        assertThat(ai.started.dataVersion().duckdbPath()).isEqualTo("duckdb/finance-9.duckdb");
        assertThat(ai.started.dataVersion().embed()).isEqualTo("bge-m3@abc");
        assertThat(evaluationRepository.findById(response.evaluationId()).orElseThrow().getDataVersionId())
                .isEqualTo(version.getId());
    }

    @Test
    void 보기_권한이면_K002이고_아무것도_만들지_않는다() {
        prediction(JobStatus.SUCCEEDED, PREDICTION_RESULT, "[\"c1\"]");

        assertThatThrownBy(() -> evaluationService.start(viewer, analysisId))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_EDIT_DENIED);
        assertThat(evaluationRepository.findRefsByAnalysisRunId(analysisId)).isEmpty();
        assertThat(ai.started).isNull();
    }

    @Test
    void 성공한_질문_생성이_없으면_P003() {
        prediction(JobStatus.RUNNING, null, "[\"c1\"]");
        prediction(JobStatus.FAILED, null, "[\"c1\"]");

        assertThatThrownBy(() -> evaluationService.start(editor, analysisId))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.EVALUATION_NO_PREDICTION);
        assertThat(evaluationRepository.findRefsByAnalysisRunId(analysisId)).isEmpty();
    }

    @Test
    void 성공한_질문_생성에_남은_질문이_없으면_P003이고_ai에_보내지_않는다() {
        prediction(JobStatus.SUCCEEDED, """
                {"schemaVersion": 1, "questions": [], "assumptions": [], "meta": {}}""", "[\"c1\"]");

        assertThatThrownBy(() -> evaluationService.start(editor, analysisId))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.EVALUATION_NO_PREDICTION);
        assertThat(evaluationRepository.findRefsByAnalysisRunId(analysisId)).isEmpty();
        assertThat(ai.started).isNull();
    }

    @Test
    void 질문을_다시_만들면_예전_질문의_평가는_싣지_않고_진행_중이던_예전_평가도_돌려주지_않는다() {
        PredictionRun oldPrediction = prediction(JobStatus.SUCCEEDED, PREDICTION_RESULT, "[\"c1\"]");
        EvaluationStartResponse done = evaluationService.start(editor, analysisId);
        complete(done.jobId(), EMPTY_EVALUATION);
        EvaluationStartResponse running = evaluationService.start(editor, analysisId);
        assertThat(queryService.of(analysisId)).isNotNull();

        PredictionRun newPrediction = prediction(JobStatus.SUCCEEDED, PREDICTION_RESULT, "[\"c1\"]");

        assertThat(queryService.of(analysisId)).isNull();
        EvaluationStartResponse fresh = evaluationService.start(editor, analysisId);
        assertThat(fresh.evaluationId()).isNotEqualTo(running.evaluationId());
        assertThat(ai.started.predictionRunId()).isEqualTo(newPrediction.getId().toString());
        // 예전 질문의 평가가 뒤늦게 끝나도 지금 질문 옆에 싣지 않는다
        complete(running.jobId(), EMPTY_EVALUATION);
        assertThat(queryService.of(analysisId)).isNull();
        complete(fresh.jobId(), EMPTY_EVALUATION);
        assertThat(queryService.of(analysisId)).isNotNull();
        assertThat(evaluationRepository.findRefsByPredictionRunId(oldPrediction.getId())).hasSize(2);
    }

    @Test
    void 평가_기간이_시작되지_않았으면_P004이고_기간을_넓히지_않는다() {
        prediction(JobStatus.SUCCEEDED, PREDICTION_RESULT, "[\"c1\"]");
        ai.today = LocalDate.of(2026, 6, 30);

        assertThatThrownBy(() -> evaluationService.start(editor, analysisId))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.EVALUATION_NOT_READY);
        assertThat(evaluationRepository.findRefsByAnalysisRunId(analysisId)).isEmpty();
        assertThat(ai.started).isNull();
    }

    @Test
    void 끝나지_않은_평가가_있으면_새로_만들지_않고_그_작업을_돌려준다() {
        prediction(JobStatus.SUCCEEDED, PREDICTION_RESULT, "[\"c1\"]");
        EvaluationStartResponse first = evaluationService.start(editor, analysisId);
        ai.started = null;

        EvaluationStartResponse again = evaluationService.start(editor, analysisId);

        assertThat(again).isEqualTo(first);
        assertThat(evaluationRepository.findRefsByAnalysisRunId(analysisId)).hasSize(1);
        assertThat(ai.started).isNull();
    }

    @Test
    void ai가_거절하면_실행은_남고_작업은_실패하며_다시_평가하면_새로_쌓는다() {
        prediction(JobStatus.SUCCEEDED, PREDICTION_RESULT, "[\"c1\"]");
        ai.startError = new AiCallRejectedException("아직 지원하지 않는 작업입니다.");

        EvaluationStartResponse failed = evaluationService.start(editor, analysisId);

        Job job = jobRepository.findById(failed.jobId()).orElseThrow();
        assertThat(job.getStatus()).isEqualTo(JobStatus.FAILED);
        assertThat(job.getErrorMessage()).isEqualTo("아직 지원하지 않는 작업입니다.");

        ai.startError = null;
        EvaluationStartResponse next = evaluationService.start(editor, analysisId);
        assertThat(next.evaluationId()).isNotEqualTo(failed.evaluationId());
        assertThat(evaluationRepository.findRefsByAnalysisRunId(analysisId)).hasSize(2);
    }

    @Test
    void 결과를_근거_확인해_저장하고_분석_조회에는_가장_최근_성공한_평가를_끝난_시각과_함께_싣는다() {
        prediction(JobStatus.SUCCEEDED, PREDICTION_RESULT, "[\"c1\"]");
        assertThat(queryService.of(analysisId)).isNull();
        EvaluationStartResponse first = evaluationService.start(editor, analysisId);
        complete(first.jobId(), """
                {"schemaVersion": 1, "target": {"label": "2Q26"}, "issueBasis": "report", "summary": "예전 총평",
                 "reports": [], "issues": [], "matches": [], "missed": [], "checks": [], "precision": null, "recall": null}""");

        EvaluationStartResponse second = evaluationService.start(editor, analysisId);
        complete(second.jobId(), """
                {"schemaVersion": 1, "target": {"label": "2Q26"}, "issueBasis": "report", "summary": "총평",
                 "reports": [{"id": "r1", "nid": "95120", "cite": "[report:95120]", "broker": "삼성증권", "publishedDate": "2026-08-08"},
                             {"id": "r2", "nid": "95121", "cite": "[report:95121]", "broker": "KB", "publishedDate": "2026-08-25"}],
                 "issues": [{"id": "i1", "title": "감가상각", "reports": ["r1"]}, {"id": "i2", "title": "요금", "reports": ["r2"]}],
                 "matches": [{"questionId": "q1", "question": "…", "issueId": "i1", "verdict": "hit", "reason": "…"},
                             {"questionId": "q2", "question": "…", "issueId": "i2", "verdict": "hit", "reason": "…"}],
                 "missed": [],
                 "checks": [{"assumptionId": "a1", "cite": "[20260514000321:D310000#r3c0]",
                             "actualCite": "[20260814000321:D310000#r3c0]", "actualCites": ["[20260814000321:D310000#r3c0]"]}],
                 "precision": 100, "recall": 100, "meta": {"warnings": ["경고"]}}""");
        // 그 뒤 다시 평가하다 실패해도 이전 성공 결과를 그대로 싣는다
        ai.startError = new AiCallRejectedException("거절");
        evaluationService.start(editor, analysisId);

        EvaluationRun saved = evaluationRepository.findByJobId(second.jobId()).orElseThrow();
        // 기준 시점(08-20) 뒤 리포트 r2와 그 쟁점 i2를 빼고, q2는 빗나감으로 바꾼다
        assertThat(saved.getDroppedCiteCount()).isEqualTo(4);
        Map<String, Object> evaluation = queryService.of(analysisId);
        assertThat(evaluation.get("summary")).isEqualTo("총평");
        assertThat(evaluation.get("reports")).asInstanceOf(org.assertj.core.api.InstanceOfAssertFactories.LIST).hasSize(1);
        assertThat(evaluation.get("precision")).isEqualTo(50);
        assertThat(evaluation.get("recall")).isEqualTo(100);
        assertThat(evaluation.get("checks")).asInstanceOf(org.assertj.core.api.InstanceOfAssertFactories.LIST).hasSize(1);
        assertThat(evaluation.get("target")).isEqualTo(Map.of("label", "2Q26", "quarter", "2026Q2",
                "from", "2026-07-01", "to", "2026-09-30", "asOfDate", "2026-08-20"));
        assertThat(evaluation.get("evaluatedAt")).isEqualTo(NOW);
    }

    @Test
    void 평가_작업_상태는_바탕_분석_캔버스의_보기_권한자가_본다() {
        prediction(JobStatus.SUCCEEDED, PREDICTION_RESULT, "[\"c1\"]");
        EvaluationStartResponse started = evaluationService.start(editor, analysisId);
        Long outsider = IDS.incrementAndGet();

        accessPolicy.requireView(started.jobId(), viewer, false);
        assertThatThrownBy(() -> accessPolicy.requireView(started.jobId(), outsider, false))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        assertThatThrownBy(() -> accessPolicy.requireView(-1L, viewer, true))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.ACCESS_DENIED);
    }

    /** 작업을 성공으로 끝내고 결과 저장 처리기를 부른다(JobService가 작업 행을 잠근 트랜잭션에서 하는 것과 같다). */
    private void complete(Long jobId, String resultJson) {
        tx.executeWithoutResult(status -> {
            Object result = tools.jackson.databind.json.JsonMapper.builder().build().readValue(resultJson, Object.class);
            resultHandler.saveResult(jobId, result);
            Job job = jobRepository.findById(jobId).orElseThrow();
            job.succeed(NOW);
            jobRepository.save(job);
        });
    }

    private PredictionRun prediction(JobStatus status, String result, String claimIds) {
        Job job = Job.create(JobType.PREDICTION);
        if (status != JobStatus.QUEUED) {
            job.assignExternalJobId("ext-" + System.nanoTime());
            job.start(NOW);
        }
        if (status == JobStatus.SUCCEEDED) {
            job.succeed(NOW);
        } else if (status == JobStatus.FAILED) {
            job.fail("실패", NOW);
        }
        Long jobId = jobRepository.save(job).getId();
        PredictionRun run = PredictionRun.start(analysisId, AS_OF, jobId, editor, claimIds);
        if (result != null) {
            run.complete(result, 0);
        }
        return predictionRepository.save(run);
    }

    @TestConfiguration
    static class TestBeans {

        @Bean
        FakeAi fakeAi() {
            return new FakeAi();
        }

        /** 오늘은 {@link FakeAi#today}로 정한다(테스트마다 바꿀 수 있게). */
        @Bean
        Clock clock(FakeAi ai) {
            return new Clock() {
                @Override
                public ZoneId getZone() {
                    return ZoneId.systemDefault();
                }

                @Override
                public Clock withZone(ZoneId zone) {
                    return this;
                }

                @Override
                public Instant instant() {
                    return ai.today.atTime(10, 0).atZone(getZone()).toInstant();
                }
            };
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
        AnalysisService analysisService() {
            return Mockito.mock(AnalysisService.class);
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
            throw new UnsupportedOperationException("평가는 캔버스 상태를 읽지 않는다");
        }
    }

    /** 시작 요청을 기록하고 실패를 정할 수 있는 ai 서비스 대역. 테스트의 오늘도 여기에 둔다. */
    static class FakeAi implements PythonAiClient {
        volatile EvaluationRequest started;
        volatile RuntimeException startError;
        volatile LocalDate today = TODAY;

        void reset() {
            started = null;
            startError = null;
            today = TODAY;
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
        public JobStartResponse startEvaluation(EvaluationRequest request) {
            started = request;
            if (startError != null) {
                throw startError;
            }
            return new JobStartResponse("ext-e-" + request.evaluationRunId());
        }

        @Override
        public JobStartResponse startCardPlan(CardPlanRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startPrediction(PredictionRequest request) {
            throw new UnsupportedOperationException();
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
