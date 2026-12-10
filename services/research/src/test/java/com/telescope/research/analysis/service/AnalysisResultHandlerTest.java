package com.telescope.research.analysis.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.analysis.entity.AnalysisRun;
import com.telescope.research.analysis.entity.AnalysisRunDocument;
import com.telescope.research.analysis.repository.AnalysisRunDocumentRepository;
import com.telescope.research.analysis.repository.AnalysisRunRepository;
import com.telescope.research.document.entity.Document;
import com.telescope.research.document.entity.DocumentVersion;
import com.telescope.research.document.repository.DocumentRepository;
import com.telescope.research.document.repository.DocumentVersionRepository;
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
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import java.time.Clock;
import java.time.LocalDate;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/**
 * 분석 결과의 근거 확인(범위 C6·C10, 기준 시점 C9)과 저장. 작업 폴링({@link JobService#getJob})을 거쳐 저장되는 흐름도 본다.
 * 실제 PostgreSQL에 커밋되는 상태로 확인한다.
 */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, AnalysisResultHandler.class, JobService.class, JobTransports.class,
        AnalysisResultHandlerTest.TestBeans.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class AnalysisResultHandlerTest {

    private static final JsonMapper JSON = JsonMapper.builder().build();
    private static final String SNAPSHOT = """
            {"quarter": "2026년 1분기", "cards": [
              {"id": "t1", "kind": "table", "tableId": "SKT_2026Q1_is", "rows": [3, 5], "cols": [0, 1]},
              {"id": "d1", "kind": "dash", "panel": "kpi"}
            ], "links": []}""";

    @Autowired AnalysisResultHandler handler;
    @Autowired JobService jobService;
    @Autowired AnalysisRunRepository runRepository;
    @Autowired AnalysisRunDocumentRepository runDocumentRepository;
    @Autowired DocumentRepository documentRepository;
    @Autowired DocumentVersionRepository versionRepository;
    @Autowired JobRepository jobRepository;
    @Autowired TransactionTemplate tx;
    @Autowired FakeAi ai;

    Long allowedVersion;
    Long otherVersion;

    @BeforeEach
    void setUp() {
        allowedVersion = documentVersion();
        otherVersion = documentVersion();
    }

    @Test
    void 범위_밖이거나_기준_시점_뒤이거나_근거가_없는_것만_빼고_나머지는_그대로_저장한다() {
        AnalysisRun run = run();

        tx.executeWithoutResult(s -> handler.saveResult(run.getJobId(), JSON.readValue("""
                {"schemaVersion": 1,
                 "review": {
                   "overall": {"verdict": "보통", "text": "총평"},
                   "claims": [{"id": "c1", "verdict": "충분", "evidence": [
                     {"cite": "[SKT_2026Q1_is#r3c1]", "publishedDate": "2026-03-10"},
                     {"cite": "[SKT_2026Q1_is#r4c1]", "publishedDate": "2026-03-10"},
                     {"cite": "[doc:%d]", "publishedDate": "2026-03-31"},
                     {"cite": "[doc:%d]", "publishedDate": "2026-02-01"},
                     {"cite": "[dash:kpi#영업이익@1]", "publishedDate": "2026-04-01"},
                     {"cite": "[dash:kpi#영업이익@1]"},
                     {"cite": "[SKT_2026Q1_is#r5c0]", "publishedDate": "2026/03/10"}
                   ]}],
                   "insights": [{"id": "moves", "facts": [
                     {"text": "근거 있는 사실", "cite": "[SKT_2026Q1_is#r5c0]", "publishedDate": "2026-03-10"},
                     {"text": "범위 밖 사실", "cite": "[c_01]", "publishedDate": "2026-03-10"},
                     {"text": "근거 없는 사실"}
                   ], "ai": "해석"}],
                   "note": "정리 글 [doc:999]"
                 },
                 "meta": {"skippedCards": [{"cardId": "d1", "reason": "DASH_NOT_SUPPORTED"}], "droppedCites": 2,
                          "warnings": ["재무 데이터 판이 없습니다."]}}
                """.formatted(allowedVersion, otherVersion), Map.class)));

        AnalysisRun saved = runRepository.findById(run.getId()).orElseThrow();
        assertThat(saved.getDroppedCiteCount()).isEqualTo(7);
        JsonNode result = JSON.readTree(saved.getResult());
        assertThat(result.path("review").path("claims").get(0).path("evidence"))
                .extracting(e -> e.path("cite").asString())
                .containsExactly("[SKT_2026Q1_is#r3c1]", "[doc:" + allowedVersion + "]");
        assertThat(result.path("review").path("claims").get(0).path("verdict").asString()).isEqualTo("충분");
        assertThat(result.path("review").path("insights").get(0).path("facts"))
                .extracting(f -> f.path("text").asString())
                .containsExactly("근거 있는 사실");
        assertThat(result.path("review").path("note").asString()).isEqualTo("정리 글 [doc:999]");
        assertThat(result.path("meta").path("droppedCites").asInt()).isEqualTo(2);
        assertThat(result.path("meta").path("skippedCards").get(0).path("cardId").asString()).isEqualTo("d1");
        assertThat(result.path("schemaVersion").asInt()).isEqualTo(1);
    }

    @Test
    void 목록_자리에_목록이_아닌_값이_오면_확인하지_않고_저장하지_않는다() {
        AnalysisRun run = run();

        tx.executeWithoutResult(s -> handler.saveResult(run.getJobId(), JSON.readValue("""
                {"schemaVersion": 1,
                 "review": {
                   "claims": [
                     {"id": "c1", "evidence": {"cite": "[doc:999]", "publishedDate": "2026-04-01"}},
                     {"id": "c2", "evidence": [{"cite": "[SKT_2026Q1_is#r3c1]", "publishedDate": "2026-03-10"}]},
                     {"id": "c3"},
                     {"id": "c4", "evidence": null}
                   ],
                   "insights": {"id": "moves", "facts": [{"cite": "[doc:999]", "publishedDate": "2026-04-01"}]}
                 }}
                """, Map.class)));

        AnalysisRun saved = runRepository.findById(run.getId()).orElseThrow();
        assertThat(saved.getDroppedCiteCount()).isEqualTo(2);
        JsonNode review = JSON.readTree(saved.getResult()).path("review");
        assertThat(review.path("claims").get(0).path("evidence").isArray()).isTrue();
        assertThat(review.path("claims").get(0).path("evidence").isEmpty()).isTrue();
        assertThat(review.path("claims").get(1).path("evidence")).hasSize(1);
        assertThat(review.path("claims").get(2).has("evidence")).isFalse();
        assertThat(review.path("claims").get(3).path("evidence").isNull()).isTrue();
        assertThat(review.path("insights").isArray()).isTrue();
        assertThat(review.path("insights").isEmpty()).isTrue();
        assertThat(saved.getResult()).doesNotContain("doc:999");
    }

    @Test
    void review가_없는_결과는_받은_그대로_저장한다() {
        AnalysisRun run = run();

        tx.executeWithoutResult(s -> handler.saveResult(run.getJobId(), Map.of("fake", true)));

        AnalysisRun saved = runRepository.findById(run.getId()).orElseThrow();
        assertThat(saved.getResult()).contains("fake");
        assertThat(saved.getDroppedCiteCount()).isZero();
    }

    @Test
    void 작업에_연결된_분석_실행이_없으면_예외로_다시_시도하게_한다() {
        Long jobId = jobRepository.save(Job.create(JobType.ANALYSIS)).getId();

        assertThatThrownBy(() -> tx.executeWithoutResult(s -> handler.saveResult(jobId, Map.of())))
                .isInstanceOf(IllegalStateException.class);
    }

    @Test
    void 작업을_조회해_ai가_끝났다고_하면_결과가_저장되고_작업이_끝난다() {
        AnalysisRun run = run();
        jobService.markStarted(run.getJobId(), "ext-r");
        ai.status = new JobStatusResponse("ext-r", AiJobStatus.SUCCEEDED, Map.of("schemaVersion", 1,
                "review", Map.of("claims", java.util.List.of(Map.of("id", "c1", "evidence", java.util.List.of(
                        Map.of("cite", "[KT_2026Q1_is#r1c1]", "publishedDate", "2026-03-10")))))), null);

        assertThat(jobService.getJob(run.getJobId()).status()).isEqualTo(JobStatus.SUCCEEDED);

        AnalysisRun saved = runRepository.findById(run.getId()).orElseThrow();
        assertThat(saved.getDroppedCiteCount()).isEqualTo(1);
        assertThat(JSON.readTree(saved.getResult()).path("review").path("claims").get(0).path("evidence").isEmpty())
                .isTrue();
    }

    /** 2026년 1분기 캔버스의 분석 실행. 허용 문서는 {@code allowedVersion} 하나다. */
    private AnalysisRun run() {
        Long jobId = jobRepository.save(Job.create(JobType.ANALYSIS)).getId();
        AnalysisRun run = runRepository.save(AnalysisRun.start(1L, 120L, SNAPSHOT, "[]",
                LocalDate.of(2026, 3, 31), null, jobId, 3L, null));
        runDocumentRepository.save(AnalysisRunDocument.of(run.getId(), allowedVersion, AnalysisRunDocument.Role.EVIDENCE));
        return run;
    }

    private Long documentVersion() {
        Document doc = documentRepository.save(Document.upload("SKT", "근거"));
        Long jobId = jobRepository.save(Job.create(JobType.DOCUMENT_PREPARATION)).getId();
        return versionRepository.save(DocumentVersion.upload(doc, jobId, 3L, 1L, LocalDate.of(2026, 2, 1), "k-" + jobId))
                .getId();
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
        FakeAi fakeAi() {
            return new FakeAi();
        }
    }

    /** 상태 응답을 정할 수 있는 ai 서비스 대역. */
    static class FakeAi implements PythonAiClient {
        volatile JobStatusResponse status;

        @Override
        public JobStatusResponse getJobStatus(JobType jobType, String jobId) {
            return status;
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
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startDataSync(DataSyncRequest request) {
            throw new UnsupportedOperationException();
        }
    }
}
