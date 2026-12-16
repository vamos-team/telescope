package com.telescope.research.cardplan.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.company.service.CompanyCatalog;
import com.telescope.research.company.TestCompanies;
import com.telescope.research.cardplan.dto.CardPlanResponse;
import com.telescope.research.cardplan.dto.CardPlanStartRequest;
import com.telescope.research.cardplan.dto.CardPlanStartResponse;
import com.telescope.research.cardplan.dto.CardPlanSummaryResponse;
import com.telescope.research.cardplan.entity.CardPlanRun;
import com.telescope.research.cardplan.repository.CardPlanRunRepository;
import com.telescope.research.datasync.entity.DataSyncRun;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.repository.DataSyncRunRepository;
import com.telescope.research.datasync.repository.DataVersionRepository;
import com.telescope.research.datasync.service.DataSyncProperties;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.AnalysisDocument;
import com.telescope.research.document.service.DocumentService;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.infra.canvas.CanvasSnapshotResponse;
import com.telescope.research.infra.python.AiCallFailedException;
import com.telescope.research.infra.python.AiJobStatus;
import com.telescope.research.infra.python.AnalysisRequest;
import com.telescope.research.infra.python.CardPlanRequest;
import com.telescope.research.infra.python.DataSyncRequest;
import com.telescope.research.infra.python.DocumentPreparationRequest;
import com.telescope.research.infra.python.JobStartResponse;
import com.telescope.research.infra.python.JobStatusResponse;
import com.telescope.research.infra.python.NewsLiveClient;
import com.telescope.research.infra.python.NewsLiveException;
import com.telescope.research.infra.python.NewsPinned;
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
import tools.jackson.databind.JsonNode;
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
import java.util.concurrent.atomic.AtomicLong;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;

/**
 * 프롬프트 카드 구성(#527): 시작 순서(입력 확인 → 권한 → 캔버스 상태 → 기준 시점·허용 문서 → 실행·작업 저장 → ai 시작),
 * 결과의 범위 재확인 저장, 목록·조회 권한. 실제 PostgreSQL에 커밋되는 상태로 확인한다. 재확인 규칙 자체는 {@code CardPlanCheckTest}.
 */
@DataJpaTest(properties = "app.job.result-save-max-attempts=2")
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, CardPlanService.class, CardPlanResultHandler.class,
        CardPlanLiveNews.class, JobService.class, JobTransports.class, CardPlanServiceTest.TestBeans.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class CardPlanServiceTest {

    private static final AtomicLong IDS = new AtomicLong(19000);
    private static final Map<String, Object> TABLE = Map.of("id", "t1", "kind", "table",
            "tableId", "20260310000123:D310000", "rows", List.of(3, 5), "cols", List.of(0, 1));

    @Autowired CardPlanService cardPlanService;
    @Autowired CardPlanRunRepository runRepository;
    @Autowired JobRepository jobRepository;
    @Autowired JobService jobService;
    @Autowired FakeCanvas canvas;
    @Autowired FakeAi ai;
    @Autowired DocumentService documentService;
    @Autowired DataSyncService dataSyncService;
    @Autowired NewsLiveClient newsLive;
    @Autowired DataVersionRepository dataVersionRepository;
    @Autowired DataSyncRunRepository syncRunRepository;

    Long canvasId;
    Long owner;
    Long editor;
    Long viewer;

    @BeforeEach
    void setUp() {
        canvasId = IDS.incrementAndGet();
        owner = IDS.incrementAndGet();
        editor = IDS.incrementAndGet();
        viewer = IDS.incrementAndGet();
        canvas.reset("2026년 1분기", List.of(TABLE));
        canvas.roles.put(owner, "owner");
        canvas.roles.put(editor, "edit");
        canvas.roles.put(viewer, "view");
        ai.reset();
        Mockito.reset(documentService, dataSyncService, newsLive);
        when(documentService.analysisDocuments(any(), any(), any())).thenReturn(
                List.of(new AnalysisDocument(17L, 41L, "SKT", LocalDate.of(2026, 2, 10), null)));
        when(dataSyncService.activeVersion()).thenReturn(Optional.empty());
    }

    private CardPlanStartRequest request(String prompt) {
        return new CardPlanStartRequest(canvasId, prompt);
    }

    @Test
    void 편집_권한자가_시작하면_서버가_기준_시점과_범위를_정해_저장하고_ai에_보낸다() {
        CardPlanStartResponse response = cardPlanService.start(editor, request("  SKT 해킹 사태로 영업이익 감소  "));

        CardPlanRun run = runRepository.findById(response.planId()).orElseThrow();
        assertThat(run.getJobId()).isEqualTo(response.jobId());
        assertThat(run.getAsOfDate()).isEqualTo(LocalDate.of(2026, 3, 31));  // 캔버스 분기 끝(P1)
        assertThat(run.getPrompt()).isEqualTo("SKT 해킹 사태로 영업이익 감소");
        assertThat(run.getAllowedDocuments()).contains("17").contains("41").contains("2026-02-10");
        assertThat(run.getRequestedBy()).isEqualTo(editor);
        assertThat(run.getCanvasLastSeq()).isEqualTo(120L);
        assertThat(jobRepository.findById(response.jobId()).orElseThrow().getJobType()).isEqualTo(JobType.CARD_PLAN);
        assertThat(jobRepository.findById(response.jobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);

        CardPlanRequest sent = ai.started;
        assertThat(sent.cardPlanRunId()).isEqualTo(run.getId().toString());
        assertThat(sent.asOfDate()).isEqualTo(LocalDate.of(2026, 3, 31));
        assertThat(sent.prompt()).isEqualTo("SKT 해킹 사태로 영업이익 감소");
        assertThat(sent.allowedDocuments()).extracting(d -> d.documentId()).containsExactly("17");
        assertThat(sent.canvas().cards()).hasSize(1);  // 이미 있는 카드를 다시 제안하지 않게(P5)
        assertThat(sent.dataVersion()).isNull();
    }

    @Test
    void 보기_권한이면_K002_권한이_없으면_K001이고_아무것도_만들지_않는다() {
        assertThatThrownBy(() -> cardPlanService.start(viewer, request("문장")))
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_EDIT_DENIED);
        assertThatThrownBy(() -> cardPlanService.start(IDS.incrementAndGet(), request("문장")))
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        assertThat(ai.started).isNull();
        assertThat(runRepository.findByCanvasIdOrderByIdDesc(canvasId)).isEmpty();
    }

    @Test
    void 문장이_공백뿐이면_C001() {
        assertThatThrownBy(() -> cardPlanService.start(editor, request("   ")))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT);
        assertThat(ai.started).isNull();
    }

    @Test
    void ai_응답을_못_받으면_대기로_두고_다음_조회_때_같은_요청을_다시_보낸다() {
        ai.startError = new AiCallFailedException("응답 없음");
        CardPlanStartResponse response = cardPlanService.start(editor, request("문장"));
        assertThat(jobRepository.findById(response.jobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.QUEUED);
        CardPlanRequest first = ai.started;

        ai.startError = null;
        assertThat(jobService.getJob(response.jobId()).status()).isEqualTo(JobStatus.RUNNING);
        assertThat(ai.started).isEqualTo(first);
    }

    @Test
    void 끝나면_범위를_다시_확인해_저장하고_보기_권한자도_결과를_본다() {
        CardPlanStartResponse response = cardPlanService.start(editor, request("문장"));
        ai.status = new JobStatusResponse("ext-p", AiJobStatus.SUCCEEDED, Map.of(
                "cards", List.of(
                        Map.of("key", "p1", "kind", "doc", "documentId", "17", "reason", "해킹 대응 비용 IR"),
                        Map.of("key", "p2", "kind", "doc", "documentId", "99"),                       // 허용 문서 아님
                        Map.of("key", "p3", "kind", "table", "tableId", "20260310000123:D310000",
                                "rows", List.of(3), "cols", List.of(0))),                           // 판이 없어 뺀다
                "links", List.of(Map.of("source", "p1", "target", "p3", "memo", "원인")),             // p3가 빠져 뺀다
                "meta", Map.of("warnings", List.of("경고"))), null);

        assertThat(jobService.getJob(response.jobId()).status()).isEqualTo(JobStatus.SUCCEEDED);

        CardPlanResponse shown = cardPlanService.get(viewer, response.planId());
        assertThat(shown.status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(shown.asOfDate()).isEqualTo(LocalDate.of(2026, 3, 31));
        assertThat(shown.droppedCount()).isEqualTo(3);
        assertThat(shown.warnings()).containsExactly("경고");
        @SuppressWarnings("unchecked")
        Map<String, Object> plan = (Map<String, Object>) shown.plan();
        assertThat((List<Object>) plan.get("cards")).containsExactly(
                Map.of("key", "p1", "kind", "doc", "documentId", "17", "reason", "해킹 대응 비용 IR"));
        assertThat((List<?>) plan.get("links")).isEmpty();

        List<CardPlanSummaryResponse> listed = cardPlanService.list(viewer, canvasId);
        assertThat(listed).singleElement().satisfies(s -> {
            assertThat(s.prompt()).isEqualTo("문장");
            assertThat(s.cardCount()).isEqualTo(1);
            assertThat(s.status()).isEqualTo(JobStatus.SUCCEEDED);
        });
    }

    @Test
    void ai가_붙인_사용_LLM은_그대로_저장하고_없으면_만들지_않는다() {
        Map<String, Object> llm = Map.of("settingVersion", 12, "used", List.of(Map.of("provider", "anthropic", "model", "claude-x")));
        CardPlanStartResponse withLlm = cardPlanService.start(editor, request("문장"));
        ai.status = new JobStatusResponse("ext-p", AiJobStatus.SUCCEEDED, Map.of(
                "cards", List.of(Map.of("key", "p1", "kind", "doc", "documentId", "17")), "links", List.of(), "llm", llm), null);
        assertThat(jobService.getJob(withLlm.jobId()).status()).isEqualTo(JobStatus.SUCCEEDED);

        JsonNode saved = CardPlanJson.read(runRepository.findById(withLlm.planId()).orElseThrow().getResult());
        assertThat(saved.path("llm").path("settingVersion").asInt()).isEqualTo(12);
        assertThat(saved.path("llm").path("used").get(0).path("model").asString()).isEqualTo("claude-x");
        // 화면 응답(plan)은 지금처럼 cards·links만 보인다
        @SuppressWarnings("unchecked")
        Map<String, Object> plan = (Map<String, Object>) cardPlanService.get(viewer, withLlm.planId()).plan();
        assertThat(plan).containsOnlyKeys("cards", "links");
    }

    @Test
    void ai가_사용_LLM을_붙이지_않으면_llm_칸이_없다() {
        CardPlanStartResponse response = cardPlanService.start(editor, request("문장"));
        ai.status = new JobStatusResponse("ext-p", AiJobStatus.SUCCEEDED, Map.of(
                "cards", List.of(Map.of("key", "p1", "kind", "doc", "documentId", "17")), "links", List.of()), null);
        assertThat(jobService.getJob(response.jobId()).status()).isEqualTo(JobStatus.SUCCEEDED);

        JsonNode saved = CardPlanJson.read(runRepository.findById(response.planId()).orElseThrow().getResult());
        assertThat(saved.has("llm")).isFalse();
    }

    @Test
    void 네이버에서_찾은_뉴스_카드는_고르기로_저장하고_서버_발행일로_기준_시점을_다시_본다() {
        when(dataSyncService.activeVersion()).thenReturn(Optional.of(savedDataVersion()));
        Map<String, Object> pinned = Map.of("title", "SKT 유심 해킹", "originallink", "https://www.etnews.com/1");
        Map<String, Object> broken = Map.of("title", "저장 실패", "originallink", "https://www.etnews.com/2");
        Map<String, Object> late = Map.of("title", "기준 시점 뒤", "originallink", "https://www.etnews.com/3");
        when(newsLive.pin("00159023", "", pinned)).thenReturn(new NewsPinned("bbbbbbbbbbbbbbbb", LocalDate.of(2026, 3, 30)));
        when(newsLive.pin("00159023", "", broken))
                .thenThrow(new NewsLiveException(NewsLiveException.Kind.FAILED, "저장 실패", null));
        when(newsLive.pin("00159023", "", late)).thenReturn(new NewsPinned("cccccccccccccccc", LocalDate.of(2026, 4, 1)));

        CardPlanStartResponse response = cardPlanService.start(editor, request("SKT 해킹 관련 뉴스"));
        ai.status = new JobStatusResponse("ext-p", AiJobStatus.SUCCEEDED, Map.of(
                "cards", List.of(
                        // Agent가 보낸 기사 ID·발행일(네이버 시각)은 믿지 않고 고르기 응답 값으로 바꾼다
                        Map.of("key", "n1", "kind", "news", "articleId", "news:aaaaaaaaaaaaaaaa", "publishedDate", "2026-03-29",
                                "source", "live", "company", "SKT", "item", pinned, "reason", "해킹 경위"),
                        Map.of("key", "n2", "kind", "news", "articleId", "news:dddddddddddddddd", "publishedDate", "2026-03-01",
                                "source", "live", "company", "SKT", "item", broken),                         // 저장 실패
                        Map.of("key", "n3", "kind", "news", "articleId", "news:eeeeeeeeeeeeeeee", "publishedDate", "2026-03-31",
                                "source", "live", "company", "SKT", "item", late),                           // 고정 발행일이 기준 시점 뒤
                        Map.of("key", "n4", "kind", "news", "articleId", "1111111111111111", "publishedDate", "2026-02-01")),  // 판 기사
                "links", List.of(), "meta", Map.of("warnings", List.of())), null);

        assertThat(jobService.getJob(response.jobId()).status()).isEqualTo(JobStatus.SUCCEEDED);
        CardPlanResponse shown = cardPlanService.get(viewer, response.planId());
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> cards = (List<Map<String, Object>>) ((Map<String, Object>) shown.plan()).get("cards");
        assertThat(cards).extracting(c -> c.get("key") + "=" + c.get("articleId"))
                .containsExactly("n1=bbbbbbbbbbbbbbbb", "n4=1111111111111111");
        assertThat(cards.get(0)).doesNotContainKeys("source", "item", "company", "publishedDate");
        assertThat(shown.droppedCount()).isEqualTo(2);
        assertThat(shown.warnings()).containsExactly(CardPlanLiveNews.SAVE_FAILED_WARNING.formatted(1));
    }

    @Test
    void 모두_빠지면_성공한_빈_배치안에_이유를_더한다() {
        CardPlanStartResponse response = cardPlanService.start(editor, request("문장"));
        ai.status = new JobStatusResponse("ext-p", AiJobStatus.SUCCEEDED, Map.of(
                "cards", List.of(Map.of("key", "p1", "kind", "news", "id", "news:1")),  // 뉴스는 뺀다(P9)
                "links", List.of()), null);

        assertThat(jobService.getJob(response.jobId()).status()).isEqualTo(JobStatus.SUCCEEDED);
        CardPlanResponse shown = cardPlanService.get(viewer, response.planId());
        assertThat(shown.warnings()).containsExactly(CardPlanCheck.EMPTY_WARNING);
        assertThat(shown.droppedCount()).isEqualTo(1);
    }

    @Test
    void 결과의_cards가_목록이_아니면_저장을_다시_시도하다가_한도에서_실패로_둔다() {
        CardPlanStartResponse response = cardPlanService.start(editor, request("문장"));
        ai.status = new JobStatusResponse("ext-p", AiJobStatus.SUCCEEDED, Map.of("cards", "p1", "links", List.of()), null);

        // 결과 저장 실패는 다음 조회에서 다시 시도하고 한도(app.job.result-save-max-attempts, 기본 5)에서 끝낸다
        assertThat(jobService.getJob(response.jobId()).status()).isEqualTo(JobStatus.RUNNING);
        JobStatus last = null;
        for (int i = 0; i < 5 && last != JobStatus.FAILED; i++) {
            last = jobService.getJob(response.jobId()).status();
        }
        assertThat(last).isEqualTo(JobStatus.FAILED);
        assertThat(cardPlanService.get(viewer, response.planId()).plan()).isNull();
    }

    @Test
    void 목록과_조회는_권한이_없으면_K001_없는_실행은_C002() {
        CardPlanStartResponse response = cardPlanService.start(owner, request("문장"));
        Long outsider = IDS.incrementAndGet();

        assertThatThrownBy(() -> cardPlanService.list(outsider, canvasId))
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        assertThatThrownBy(() -> cardPlanService.get(outsider, response.planId()))
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        assertThatThrownBy(() -> cardPlanService.get(viewer, 999_999_999L))
                .extracting("errorCode").isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
        CardPlanResponse running = cardPlanService.get(viewer, response.planId());
        assertThat(running.plan()).isNull();  // 끝나기 전에는 배치안이 없다
        assertThat(running.droppedCount()).isNull();
        assertThat(cardPlanService.list(viewer, canvasId)).singleElement()
                .satisfies(s -> assertThat(s.cardCount()).isNull());
    }

    /** 재무 데이터 판 행(FK 때문에 있어야 한다). 활성 여부는 목이 정하므로 비활성으로 둔다. */
    private DataVersion savedDataVersion() {
        Long jobId = jobRepository.save(Job.create(JobType.DATA_SYNC)).getId();
        Long runId = syncRunRepository.save(DataSyncRun.dartXbrl(jobId, null)).getId();
        DataVersion version = DataVersion.activeOf(runId, "duckdb/finance-" + jobId + ".duckdb", null);
        version.deactivate();
        return dataVersionRepository.save(version);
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
        DocumentService documentService() {
            return Mockito.mock(DocumentService.class);
        }

        @Bean
        DataSyncService dataSyncService() {
            return Mockito.mock(DataSyncService.class);
        }

        @Bean
        NewsLiveClient newsLiveClient() {
            return Mockito.mock(NewsLiveClient.class);
        }

        @Bean
        CompanyCatalog companyCatalog() {
            return TestCompanies.of(Map.of("00159023", "SKT", "00190321", "KT"));
        }
    }

    /** 권한과 캔버스 상태를 정할 수 있는 canvas 서비스 대역. */
    static class FakeCanvas implements CanvasClient {
        final Map<Long, String> roles = new java.util.concurrent.ConcurrentHashMap<>();
        volatile String quarter;
        volatile List<Map<String, Object>> cards;

        void reset(String quarter, List<Map<String, Object>> cards) {
            roles.clear();
            this.quarter = quarter;
            this.cards = cards;
        }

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
            requireView(canvasId, userId);
            return new CanvasSnapshotResponse(canvasId, quarter, 120L, cards, List.of(), List.of());
        }
    }

    /** 시작 요청을 기록하고 실패·상태를 정할 수 있는 ai 서비스 대역. */
    static class FakeAi implements PythonAiClient {
        volatile CardPlanRequest started;
        volatile RuntimeException startError;
        volatile JobStatusResponse status;

        void reset() {
            started = null;
            startError = null;
            status = null;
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
        public JobStartResponse startCardPlan(CardPlanRequest request) {
            started = request;
            if (startError != null) {
                throw startError;
            }
            return new JobStartResponse("ext-p");
        }

        @Override
        public JobStatusResponse getJobStatus(JobType jobType, String jobId) {
            return status != null ? status : new JobStatusResponse(jobId, AiJobStatus.RUNNING, null, null);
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
