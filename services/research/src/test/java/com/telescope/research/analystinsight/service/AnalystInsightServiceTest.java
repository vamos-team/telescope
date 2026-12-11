package com.telescope.research.analystinsight.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.company.service.JpaCompanyCatalog;
import com.telescope.research.analystinsight.dto.AnalystInsightResponse;
import com.telescope.research.analystinsight.dto.AnalystInsightStarted;
import com.telescope.research.analystinsight.dto.AnalystInsightStatus;
import com.telescope.research.analystinsight.entity.AnalystInsightRun;
import com.telescope.research.analystinsight.repository.AnalystInsightRunRepository;
import com.telescope.research.analystview.service.AnalystResultChecks;
import com.telescope.research.datasync.entity.DataSyncRun;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.event.DataVersionActivated;
import com.telescope.research.datasync.repository.DataSyncRunRepository;
import com.telescope.research.datasync.repository.DataVersionRepository;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.AnalysisDocument;
import com.telescope.research.document.service.DocumentService;
import com.telescope.research.infra.python.AiCallFailedException;
import com.telescope.research.infra.python.AiJobStatus;
import com.telescope.research.infra.python.AnalysisRequest;
import com.telescope.research.infra.python.AnalystInsightRequest;
import com.telescope.research.infra.python.AnalystViewRequest;
import com.telescope.research.infra.python.CardPlanRequest;
import com.telescope.research.infra.python.DataSyncRequest;
import com.telescope.research.infra.python.DocumentPreparationRequest;
import com.telescope.research.infra.python.EvaluationRequest;
import com.telescope.research.infra.python.JobStartResponse;
import com.telescope.research.infra.python.JobStatusResponse;
import com.telescope.research.infra.python.PredictionRequest;
import com.telescope.research.infra.python.PythonAiClient;
import com.telescope.research.infra.python.SummaryRequest;
import com.telescope.research.job.entity.Job;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobRepository;
import com.telescope.research.job.service.JobService;
import com.telescope.research.job.service.JobTransports;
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
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.when;

/**
 * 둘러보기 연간 애널리스트 Agent(#669): 관리자 실행·배치의 생성 규칙(회사·연도·기준 시점·허용 문서, 중복 건너뛰기), 상태 조회,
 * 결과 재확인 저장. 실제 PostgreSQL에 커밋되는 상태로 확인한다. 연도는 설정으로 2024·2025 두 해만 둔다.
 */
@DataJpaTest(properties = {"app.job.result-save-max-attempts=2", "app.analyst-insight.years=2024,2025"})
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, JpaCompanyCatalog.class, AnalystInsightService.class,
        AnalystInsightResultHandler.class, JobService.class, JobTransports.class, AnalystInsightServiceTest.TestBeans.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class AnalystInsightServiceTest {

    private static final String CELL_2025 = "[20250314000111:D320000#r5c0]";
    private static final String CELL_2026 = "[20260314000111:D320000#r5c0]";
    private static final String NEWS = "[news:0123456789abcdef]";

    @Autowired AnalystInsightService service;
    @Autowired AnalystInsightRunRepository runRepository;
    @Autowired AnalystInsightProperties properties;
    @Autowired JobRepository jobRepository;
    @Autowired JobService jobService;
    @Autowired DataSyncRunRepository syncRunRepository;
    @Autowired DataVersionRepository dataVersionRepository;
    @Autowired FakeAi ai;
    @Autowired DocumentService documentService;
    @Autowired DataSyncService dataSyncService;

    DataVersion version;

    @BeforeEach
    void setUp() {
        ai.reset();
        Mockito.reset(documentService, dataSyncService);
        version = savedDataVersion();
        when(dataSyncService.activeVersion()).thenReturn(Optional.of(version));
        when(documentService.publicDocuments(eq(version.getId()), any())).thenAnswer(inv -> {
            LocalDate asOf = inv.getArgument(1);
            List<AnalysisDocument> docs = new ArrayList<>();
            docs.add(new AnalysisDocument(17L, 41L, "SKT", LocalDate.of(asOf.getYear(), 11, 10), "ir:skt@1"));
            docs.add(new AnalysisDocument(18L, 42L, "KT", LocalDate.of(asOf.getYear(), 11, 12), "ir:kt@1"));
            docs.add(new AnalysisDocument(19L, 43L, "SKB", LocalDate.of(asOf.getYear(), 11, 13), "ir:skb@1"));
            return docs;
        });
    }

    @Test
    void 관리자가_전체를_실행하면_3사_곱하기_연도를_만들고_회사별_문서와_연말_기준_시점을_보낸다() {
        List<AnalystInsightStarted> started = service.generateByAdmin(7L, null, null);

        assertThat(started).hasSize(6);
        assertThat(started).extracting(AnalystInsightStarted::company, AnalystInsightStarted::year)
                .contains(org.assertj.core.groups.Tuple.tuple("SKT", 2024), org.assertj.core.groups.Tuple.tuple("LGU+", 2025));
        AnalystInsightRequest sent = ai.started.get(runOf(started, "KT", 2025).toString());
        assertThat(sent.asOfDate()).isEqualTo(LocalDate.of(2025, 12, 31));
        assertThat(sent.dataVersion().id()).isEqualTo(version.getId());
        assertThat(sent.allowedDocuments()).extracting(d -> d.documentVersionId()).containsExactly("42");  // KT 문서만
        assertThat(ai.started.get(runOf(started, "LGU+", 2025).toString()).allowedDocuments()).isEmpty();  // 없어도 되돌리지 않는다

        AnalystInsightRun run = runRepository.findById(runOf(started, "KT", 2025)).orElseThrow();
        assertThat(run.getCreatedSource()).isEqualTo(AnalystInsightRun.SOURCE_ADMIN);
        assertThat(run.getRequestedBy()).isEqualTo(7L);
        assertThat(jobRepository.findById(run.getJobId()).orElseThrow().getJobType()).isEqualTo(JobType.ANALYST_INSIGHT);

        // 같은 판으로 진행 중이면 건너뛴다
        assertThat(service.generateByAdmin(7L, "KT", 2025)).isEmpty();
    }

    @Test
    void 회사나_연도가_틀리거나_판이_없으면_실행하지_않는다() {
        assertThatThrownBy(() -> service.generateByAdmin(7L, "SKB", null))
                .extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT);
        assertThatThrownBy(() -> service.generateByAdmin(7L, null, 2019))
                .hasMessage("연도는 2024~2025 중 하나여야 합니다.");
        assertThatThrownBy(() -> service.get("KT", 2030)).extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT);
        when(dataSyncService.activeVersion()).thenReturn(Optional.empty());
        assertThatThrownBy(() -> service.generateByAdmin(7L, null, null))
                .extracting("errorCode").isEqualTo(ErrorCode.ANALYST_VIEW_NO_DATA_VERSION);
        assertThat(service.get("KT", 2025).status()).isEqualTo(AnalystInsightStatus.NONE);
        assertThat(ai.started).isEmpty();
    }

    @Test
    void 상태는_결과가_있으면_READY_만드는_중이면_PENDING_실패면_FAILED_없으면_NONE이다() {
        assertThat(service.get("SKT", 2025).status()).isEqualTo(AnalystInsightStatus.NONE);

        List<AnalystInsightStarted> started = service.generateByAdmin(7L, "SKT", 2025);
        assertThat(service.get("SKT", 2025).status()).isEqualTo(AnalystInsightStatus.PENDING);

        ai.status = new JobStatusResponse("x", AiJobStatus.FAILED, null, "모델 실행 실패");
        jobService.getJob(started.get(0).jobId());
        AnalystInsightResponse failed = service.get("SKT", 2025);
        assertThat(failed.status()).isEqualTo(AnalystInsightStatus.FAILED);
        assertThat(failed.errorMessage()).isEqualTo("모델 실행 실패");
        assertThat(failed.result()).isNull();

        // 실패했으면 다시 만들 수 있고, 성공하면 READY
        List<AnalystInsightStarted> retry = service.generateByAdmin(7L, "SKT", 2025);
        assertThat(retry).hasSize(1);
        ai.status = succeeded(result("SKT", 2025, "근거 [doc:41].", List.of(cite("[doc:41]", "2025-11-10"))));
        assertThat(jobService.getJob(retry.get(0).jobId()).status()).isEqualTo(JobStatus.SUCCEEDED);
        AnalystInsightResponse ready = service.get("SKT", 2025);
        assertThat(ready.status()).isEqualTo(AnalystInsightStatus.READY);
        assertThat(ready.analystInsightId()).isEqualTo(retry.get(0).analystInsightId());
        assertThat(ready.asOfDate()).isEqualTo(LocalDate.of(2025, 12, 31));
        assertThat(((Map<?, ?>) ready.result()).get("company")).isEqualTo("SKT");

        // 성공한 결과가 있으면 다시 만들지 않는다
        assertThat(service.generateByAdmin(7L, "SKT", 2025)).isEmpty();
    }

    @Test
    void 결과를_저장할_때_cite와_근거_표_셀을_다시_확인하고_계약_밖_칸은_버린다() {
        AnalystInsightStarted started = service.generateByAdmin(7L, "SKT", 2025).get(0);
        Map<String, Object> result = result("SKT", 2025, "IR [doc:41]. 표 " + CELL_2025 + ". 기사 " + NEWS + ".",
                List.of(cite("[doc:41]", "2025-11-10"), cite(CELL_2025, "2025-03-14"), cite(NEWS, "2025-12-01"),
                        cite("[doc:42]", "2025-11-12"),                       // 다른 회사 문서(허용 목록 밖)
                        cite(CELL_2026, "2026-03-14"),                        // 기준 시점 뒤 접수 표
                        cite("[news:bad]", "2025-12-01"),                     // 기사 ID 모양이 아님
                        cite("[dash:v2:perf_combo:SKT:y:consolidated:eok#매출@2025]", "2025-03-14"),  // 대시보드는 받지 않음
                        cite(NEWS, "2026-01-02")));                           // 기준 시점 뒤 기사
        result.put("evidenceTables", List.of(
                Map.of("tableId", "20250314000111:D320000", "rows", List.of(5), "cols", List.of(0)),
                Map.of("tableId", "20260314000111:D320000", "rows", List.of(5), "cols", List.of(0)),  // 기준 시점 뒤
                Map.of("tableId", "SKT_2025", "rows", List.of(5), "cols", List.of(0)),                // 모양이 다름
                Map.of("tableId", "20250314000111:D320000", "rows", List.of(), "cols", List.of(0))));  // 행 없음
        result.put("predictedPrice", 128901.5);
        result.put("currentPrice", Map.of("value", 52300, "unit", "원", "date", "2026-01-02"));
        ai.status = succeeded(result);

        assertThat(jobService.getJob(started.jobId()).status()).isEqualTo(JobStatus.SUCCEEDED);
        AnalystInsightResponse shown = service.get("SKT", 2025);
        assertThat(shown.droppedCiteCount()).isEqualTo(5);
        Map<?, ?> saved = (Map<?, ?>) shown.result();
        assertThat(saved.containsKey("predictedPrice")).isFalse();
        assertThat(saved.get("currentPrice")).isNull();
        assertThat(((List<?>) ((Map<?, ?>) saved.get("meta")).get("warnings")).stream().map(Object::toString).toList())
                .contains(AnalystResultChecks.PRICE_AFTER_AS_OF_WARNING);
        assertThat((List<?>) saved.get("evidenceTables")).hasSize(1);
        List<?> cites = (List<?>) ((Map<?, ?>) saved.get("summary")).get("cites");
        assertThat(cites.stream().map(c -> (Object) ((Map<?, ?>) c).get("cite")).toList())
                .containsExactlyInAnyOrder("[doc:41]", CELL_2025, NEWS);
    }

    @Test
    void 연도가_다르거나_본문에_범위_밖_cite가_있으면_완료하지_않는다() {
        Map<String, Map<String, Object>> broken = new LinkedHashMap<>();
        broken.put("연도", result("SKT", 2024, "본문", List.of()));
        broken.put("본문 범위 밖", result("SKT", 2025, "다른 회사 [doc:42].", List.of(cite("[doc:42]", "2025-11-12"))));
        Map<String, Object> label = result("SKT", 2025, "본문", List.of());
        label.put("opinion", Map.of("label", "STRONG_BUY"));
        broken.put("라벨", label);

        broken.forEach((name, bad) -> {
            List<AnalystInsightStarted> started = service.generateByAdmin(7L, "SKT", 2025);
            assertThat(started).as(name).hasSize(1);
            ai.status = succeeded(bad);
            assertThat(failsAfterRetries(started.get(0).jobId())).as(name).isTrue();
            assertThat(service.get("SKT", 2025).status()).as(name).isEqualTo(AnalystInsightStatus.FAILED);
        });
    }

    @Test
    void 새_판이_활성화되면_배치가_전체를_만들고_그_사이_판이_바뀌었거나_꺼져_있으면_만들지_않는다() {
        AnalystInsightBatch batch = new AnalystInsightBatch(service, properties, Runnable::run);

        batch.onActivated(new DataVersionActivated(version.getId() + 1000));  // 이미 활성 판이 아님
        assertThat(ai.started).isEmpty();

        batch.onActivated(new DataVersionActivated(version.getId()));
        assertThat(ai.started).hasSize(6);
        assertThat(runRepository.findByCompanyAndYearAndDataVersionIdOrderByIdDesc("KT", 2024, version.getId()))
                .singleElement().satisfies(r -> {
                    assertThat(r.getCreatedSource()).isEqualTo(AnalystInsightRun.SOURCE_BATCH);
                    assertThat(r.getRequestedBy()).isNull();
                });

        ai.reset();
        new AnalystInsightBatch(service, new AnalystInsightProperties(List.of(2025), false), Runnable::run)
                .onActivated(new DataVersionActivated(version.getId()));
        assertThat(ai.started).isEmpty();
        // 설정이 없으면 켜져 있다(#727): 위 배치도 auto-generate 없이 만들었다
        assertThat(new AnalystInsightProperties(List.of(2025), null).autoGenerateEnabled()).isTrue();
    }

    @Test
    void ai_응답을_못_받아도_실행은_남고_다음_조회_때_다시_보낸다() {
        ai.startError = new AiCallFailedException("응답 없음");
        AnalystInsightStarted started = service.generateByAdmin(7L, "KT", 2024).get(0);
        assertThat(jobRepository.findById(started.jobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.QUEUED);

        ai.startError = null;
        assertThat(jobService.getJob(started.jobId()).status()).isEqualTo(JobStatus.RUNNING);
    }

    private Long runOf(List<AnalystInsightStarted> started, String company, int year) {
        return started.stream().filter(s -> s.company().equals(company) && s.year() == year).findFirst()
                .orElseThrow().analystInsightId();
    }

    private boolean failsAfterRetries(Long jobId) {
        JobStatus last = null;
        for (int i = 0; i < 5 && last != JobStatus.FAILED; i++) {
            last = jobService.getJob(jobId).status();
        }
        return last == JobStatus.FAILED;
    }

    private static Map<String, Object> result(String company, int year, String body, List<Map<String, Object>> cites) {
        Map<String, Object> summary = new LinkedHashMap<>();
        summary.put("title", "B2B 성장 속 비용 관리 주목");
        summary.put("body", body);
        summary.put("cites", cites);
        Map<String, Object> r = new LinkedHashMap<>();
        r.put("schemaVersion", 1);
        r.put("company", company);
        r.put("year", year);
        r.put("opinion", Map.of("label", "BUY", "probs", Map.of("BUY", 0.8, "HOLD", 0.15, "SELL", 0.05)));
        r.put("targetDirection", Map.of("label", "UP", "probs", Map.of("UP", 0.6, "KEEP", 0.3, "DOWN", 0.1)));
        r.put("currentPrice", Map.of("value", 52300, "unit", "원", "date", "2025-12-30"));
        r.put("agenda", List.of(Map.of("keyword", "B2B", "weight", 0.2)));
        r.put("evidenceTypes", List.of());
        r.put("summary", summary);
        r.put("evidenceTables", List.of());
        r.put("meta", new LinkedHashMap<>(Map.of("warnings", List.of())));
        return r;
    }

    private static Map<String, Object> cite(String cite, String publishedDate) {
        Map<String, Object> c = new LinkedHashMap<>();
        c.put("cite", cite);
        c.put("publishedDate", publishedDate);
        return c;
    }

    private static JobStatusResponse succeeded(Map<String, Object> result) {
        return new JobStatusResponse("x", AiJobStatus.SUCCEEDED, result, null);
    }

    /** 재무 데이터 판 행. 다른 테스트의 활성 판 조회에 끼지 않게 비활성으로 둔다(활성 여부는 목이 정한다). */
    private DataVersion savedDataVersion() {
        Long jobId = jobRepository.save(Job.create(JobType.DATA_SYNC)).getId();
        Long runId = syncRunRepository.save(DataSyncRun.dartXbrl(jobId, null)).getId();
        DataVersion v = DataVersion.activeOf(runId, "duckdb/finance-insight.duckdb", "m@c");
        v.deactivate();
        return dataVersionRepository.save(v);
    }

    @TestConfiguration
    static class TestBeans {

        @Bean
        Clock clock() {
            return Clock.fixed(LocalDate.of(2026, 12, 9).atStartOfDay(ZoneId.of("Asia/Seoul")).toInstant(),
                    ZoneId.of("Asia/Seoul"));
        }

        @Bean
        TransactionTemplate transactionTemplate(PlatformTransactionManager transactionManager) {
            return new TransactionTemplate(transactionManager);
        }

        @Bean
        FakeAi fakeAi() {
            return new FakeAi();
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

    /** 시작 요청을 기록하고 실패·상태를 정할 수 있는 ai 서비스 대역. */
    static class FakeAi implements PythonAiClient {
        final Map<String, AnalystInsightRequest> started = new ConcurrentHashMap<>();
        volatile RuntimeException startError;
        volatile JobStatusResponse status;

        void reset() {
            started.clear();
            startError = null;
            status = null;
        }

        @Override
        public JobStartResponse startAnalystInsight(AnalystInsightRequest request) {
            if (startError != null) {
                throw startError;
            }
            started.put(request.analystInsightRunId(), request);
            return new JobStartResponse("ext-i-" + request.analystInsightRunId());
        }

        @Override
        public JobStartResponse startReport(com.telescope.research.infra.python.ReportRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStatusResponse getJobStatus(JobType jobType, String jobId) {
            return status != null ? status : new JobStatusResponse(jobId, AiJobStatus.RUNNING, null, null);
        }

        @Override
        public JobStartResponse startAnalystView(AnalystViewRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startSummary(SummaryRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startEvaluation(EvaluationRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startCardPlan(CardPlanRequest request) {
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
        public JobStartResponse startPrediction(PredictionRequest request) {
            throw new UnsupportedOperationException();
        }

        @Override
        public JobStartResponse startDataSync(DataSyncRequest request) {
            throw new UnsupportedOperationException();
        }
    }
}
