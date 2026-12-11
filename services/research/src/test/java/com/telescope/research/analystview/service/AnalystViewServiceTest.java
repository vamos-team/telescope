package com.telescope.research.analystview.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.company.service.JpaCompanyCatalog;
import com.telescope.research.analystview.dto.AnalystViewResponse;
import com.telescope.research.analystview.dto.AnalystViewStartRequest;
import com.telescope.research.analystview.dto.AnalystViewStartResponse;
import com.telescope.research.analystview.entity.AnalystViewRun;
import com.telescope.research.analystview.repository.AnalystViewRunRepository;
import com.telescope.research.datasync.entity.DataSyncRun;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.repository.DataSyncRunRepository;
import com.telescope.research.datasync.repository.DataVersionRepository;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.AnalysisDocument;
import com.telescope.research.document.service.DocumentService;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.infra.canvas.CanvasSnapshotResponse;
import com.telescope.research.infra.python.AiCallFailedException;
import com.telescope.research.infra.python.AiJobStatus;
import com.telescope.research.infra.python.AnalysisRequest;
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
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.atomic.AtomicLong;
import java.util.stream.IntStream;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;

/**
 * 애널리스트 Agent(#657): 시작 확인(입력 · 권한 · 판 · IR·뉴스 카드), 진행 중 실행 돌려주기, 결과 재확인 저장, 목록 · 조회.
 * 실제 PostgreSQL에 커밋되는 상태로 확인한다.
 */
@DataJpaTest(properties = "app.job.result-save-max-attempts=2")
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, JpaCompanyCatalog.class, AnalystViewService.class, AnalystViewResultHandler.class,
        JobService.class, JobTransports.class, AnalystViewServiceTest.TestBeans.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class AnalystViewServiceTest {

    private static final AtomicLong IDS = new AtomicLong(39000);
    private static final String T1_CELL = "[20260318000532:D320000#r5c0]";
    private static final String NEWS_ID = "0123456789abcdef";

    @Autowired AnalystViewService service;
    @Autowired AnalystViewRunRepository runRepository;
    @Autowired JobRepository jobRepository;
    @Autowired JobService jobService;
    @Autowired DataSyncRunRepository syncRunRepository;
    @Autowired DataVersionRepository dataVersionRepository;
    @Autowired FakeCanvas canvas;
    @Autowired FakeAi ai;
    @Autowired DocumentService documentService;
    @Autowired DataSyncService dataSyncService;

    Long canvasId;
    Long owner;
    Long editor;
    Long viewer;
    DataVersion version;

    @BeforeEach
    void setUp() {
        canvasId = IDS.incrementAndGet();
        owner = IDS.incrementAndGet();
        editor = IDS.incrementAndGet();
        viewer = IDS.incrementAndGet();
        canvas.reset("2026년 1분기", List.of(
                card("t1", "table", "tableId", "20260318000532:D320000", "rows", List.of(5), "cols", List.of(0)),
                card("ir", "doc", "docId", "17"),                 // 허용 IR 문서 17(버전 41)
                card("ar", "doc", "docId", "18"),                 // 허용 문서 18(버전 42), IR 아님
                card("late", "doc", "docId", "19"),               // 허용 목록 밖(기준 시점 뒤 IR)
                card("news", "doc", "docId", "news:" + NEWS_ID),
                card("old", "analyst_view", "analystViewRunId", 3, "text", "예전 의견")),
                List.of(link("t1", "ir"), link("ir", "old")));
        canvas.roles.put(owner, "owner");
        canvas.roles.put(editor, "edit");
        canvas.roles.put(viewer, "view");
        ai.reset();
        Mockito.reset(documentService, dataSyncService);
        when(documentService.analysisDocuments(any(), any(), any())).thenReturn(
                List.of(new AnalysisDocument(17L, 41L, "SKT", LocalDate.of(2026, 2, 10), "ir:skt@1"),
                        new AnalysisDocument(18L, 42L, "SKT", LocalDate.of(2026, 2, 11), null)));
        when(documentService.irDocumentIds(any())).thenAnswer(inv -> {
            java.util.Collection<?> ids = inv.getArgument(0);
            return ids.contains(17L) || ids.contains(19L) ? Set.of(17L) : Set.of();
        });
        version = savedDataVersion();
        when(dataSyncService.activeVersion()).thenReturn(Optional.of(version));
    }

    private AnalystViewStartRequest request(String company, String... cards) {
        return new AnalystViewStartRequest(canvasId, List.of(cards), company);
    }

    @Test
    void 편집_권한자가_IR_카드를_골라_시작하면_범위를_고정해_저장하고_ai에_보낸다() {
        AnalystViewStartResponse response = service.start(editor, request(" SKT ", "ir", "t1"), "stela");

        AnalystViewRun run = runRepository.findById(response.analystViewId()).orElseThrow();
        assertThat(run.getJobId()).isEqualTo(response.jobId());
        assertThat(run.getAsOfDate()).isEqualTo(LocalDate.of(2026, 3, 31));
        assertThat(run.getCompany()).isEqualTo("SKT");
        assertThat(run.getDataVersionId()).isEqualTo(version.getId());
        assertThat(run.getCreatedSource()).isEqualTo("stela");
        assertThat(jobRepository.findById(response.jobId()).orElseThrow().getJobType()).isEqualTo(JobType.ANALYST_VIEW);
        assertThat(jobRepository.findById(response.jobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);

        AnalystViewRequest sent = ai.started;
        assertThat(sent.analystViewRunId()).isEqualTo(run.getId().toString());
        assertThat(sent.company()).isEqualTo("SKT");
        assertThat(sent.selectedCardIds()).containsExactly("ir", "t1");
        assertThat(sent.dataVersion().id()).isEqualTo(version.getId());
        assertThat(sent.allowedDocuments()).extracting(d -> d.documentVersionId()).containsExactly("41", "42");
    }

    @Test
    void 뉴스_카드만_골라도_시작한다() {
        service.start(editor, request("KT", "news"), "web");
        assertThat(ai.started.company()).isEqualTo("KT");
    }

    @Test
    void 입력이_틀리거나_IR_뉴스_카드가_없으면_계약_문구로_C001이고_아무것도_만들지_않는다() {
        List<String> many = IntStream.rangeClosed(0, AnalystViewStartRequest.CARDS_MAX).mapToObj(i -> "c" + i).toList();
        Map<AnalystViewStartRequest, String> bad = new LinkedHashMap<>();
        bad.put(request("SKT"), "애널리스트 Agent를 실행할 카드를 하나 이상 골라 주세요.");
        bad.put(new AnalystViewStartRequest(canvasId, many, "SKT"), "한 번에 고를 수 있는 카드는 최대 50개입니다.");
        bad.put(request("SKT", "ir", "ir"), "같은 카드를 두 번 고를 수 없습니다.");
        bad.put(request("SKB", "ir"), "회사는 SKT, KT, LGU+ 중 하나여야 합니다.");
        bad.put(request("SKT", "ir", "gone"), "고른 카드가 캔버스에 없습니다. 캔버스를 새로 고친 뒤 다시 골라 주세요.");
        // IR 아님 / 기준 시점 뒤 IR(허용 목록 밖) / 표만
        String noIr = "기준 시점 이전에 발행된 IR 또는 뉴스 카드를 함께 골라 주세요.";
        bad.put(request("SKT", "ar", "t1"), noIr);
        bad.put(request("SKT", "late"), noIr);
        bad.put(request("SKT", "t1", "old"), noIr);
        bad.forEach((req, message) -> assertThatThrownBy(() -> service.start(editor, req, "web"))
                .isInstanceOf(BusinessException.class)
                .hasMessage(message)
                .extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT));
        assertThat(ai.started).isNull();
        assertThat(runRepository.findByCanvasIdOrderByIdDesc(canvasId)).isEmpty();
    }

    @Test
    void 권한이_없거나_판이_없으면_시작하지_않는다() {
        assertThatThrownBy(() -> service.start(viewer, request("SKT", "ir"), "web"))
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_EDIT_DENIED);
        assertThatThrownBy(() -> service.start(IDS.incrementAndGet(), request("SKT", "ir"), "web"))
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        when(dataSyncService.activeVersion()).thenReturn(Optional.empty());
        assertThatThrownBy(() -> service.start(editor, request("SKT", "ir"), "web"))
                .extracting("errorCode").isEqualTo(ErrorCode.ANALYST_VIEW_NO_DATA_VERSION);
        assertThat(ai.started).isNull();
        assertThat(runRepository.findByCanvasIdOrderByIdDesc(canvasId)).isEmpty();
    }

    @Test
    void 같은_카드_집합과_회사로_진행_중이면_그_실행을_돌려주고_다르면_새로_만든다() {
        AnalystViewStartResponse first = service.start(editor, request("SKT", "ir", "t1"), "web");
        AnalystViewRequest firstSent = ai.started;

        AnalystViewStartResponse again = service.start(owner, request("SKT", "t1", "ir"), "web");  // 순서만 다름
        assertThat(again).isEqualTo(first);
        assertThat(ai.started).isSameAs(firstSent);  // 다시 보내지 않는다

        assertThat(service.start(editor, request("KT", "ir", "t1"), "web")).isNotEqualTo(first);
        assertThat(service.start(editor, request("SKT", "ir"), "web")).isNotEqualTo(first);

        // 끝난 뒤에는 같은 요청도 새 실행(다시 생성)
        ai.status = succeeded(result("SKT", "body", List.of()));
        assertThat(jobService.getJob(first.jobId()).status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(service.start(editor, request("SKT", "ir", "t1"), "web")).isNotEqualTo(first);
    }

    @Test
    void ai_응답을_못_받으면_대기로_두고_다음_조회_때_같은_요청을_다시_보낸다() {
        ai.startError = new AiCallFailedException("응답 없음");
        AnalystViewStartResponse response = service.start(editor, request("SKT", "ir"), "web");
        assertThat(jobRepository.findById(response.jobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.QUEUED);

        ai.startError = null;
        assertThat(jobService.getJob(response.jobId()).status()).isEqualTo(JobStatus.RUNNING);
    }

    @Test
    void 끝나면_cite와_칸을_다시_확인해_저장하고_계약_밖_칸은_버린다() {
        AnalystViewStartResponse response = service.start(editor, request("SKT", "ir", "news", "t1", "old"), "web");
        Map<String, Object> result = result("SKT", "IR 근거 [doc:41]. 기사 [news:" + NEWS_ID + "]. 표 " + T1_CELL + ".",
                List.of(cite("[doc:41]", "ir", "2026-02-10"),
                        cite("[news:" + NEWS_ID + "]", "news", "2026-03-02"),
                        cite(T1_CELL, "t1", "2026-03-18"),
                        cite("[doc:42]", "ar", "2026-02-11"),                       // 고르지 않은 문서
                        cite("[news:ffffffffffffffff]", "news", "2026-03-02"),     // 고르지 않은 기사
                        cite("[news:" + NEWS_ID + "]", "news", "2026-04-02"),      // 기준 시점 뒤 기사
                        cite("[doc:41]", "t1", "2026-02-10")));                     // 문서를 담지 않은 카드
        result.put("predictedPrice", 128901.5);                                       // 계약 밖 칸
        result.put("currentPrice", Map.of("value", 52300, "unit", "원", "date", "2026-04-01"));  // 기준 시점 뒤
        result.put("agenda", IntStream.range(0, 10).mapToObj(i -> Map.of("keyword", "k" + i, "weight", 0.1)).toList());
        result.put("evidenceCardIds", List.of("ir", "news", "ar", "old"));
        ai.status = succeeded(result);

        assertThat(jobService.getJob(response.jobId()).status()).isEqualTo(JobStatus.SUCCEEDED);

        AnalystViewResponse shown = service.get(viewer, response.analystViewId());
        assertThat(shown.droppedCiteCount()).isEqualTo(4);
        Map<?, ?> saved = (Map<?, ?>) shown.result();
        assertThat(saved.containsKey("predictedPrice")).isFalse();
        assertThat(saved.containsKey("currentPrice")).isTrue();
        assertThat(saved.get("currentPrice")).isNull();
        assertThat(((List<?>) ((Map<?, ?>) saved.get("meta")).get("warnings")).stream().map(Object::toString).toList())
                .contains(AnalystResultChecks.PRICE_AFTER_AS_OF_WARNING);
        assertThat((List<?>) saved.get("agenda")).hasSize(AnalystResultChecks.AGENDA_MAX);
        assertThat(saved.get("evidenceCardIds")).isEqualTo(List.of("ir", "news"));  // 고르지 않은 카드·의견 카드는 범위 밖
        List<?> cites = (List<?>) ((Map<?, ?>) saved.get("summary")).get("cites");
        assertThat(cites.stream().map(c -> (Object) ((Map<?, ?>) c).get("cite")).toList())
                .containsExactlyInAnyOrder("[doc:41]", "[news:" + NEWS_ID + "]", T1_CELL);
        // 의견 카드는 근거 스냅샷에서 빠지고, 양 끝이 범위인 연결만 남는다
        assertThat(shown.evidenceCards()).extracting(c -> c.get("id")).containsExactly("ir", "news", "t1");
        assertThat(shown.evidenceLinks()).extracting(l -> l.get("source")).containsExactly("t1");

        assertThat(service.list(viewer, canvasId)).singleElement().satisfies(item -> {
            assertThat(item.title()).isEqualTo("B2B 성장 속 비용 관리 주목");
            assertThat(item.opinion()).isEqualTo("BUY");
            assertThat(item.targetDirection()).isEqualTo("KEEP");
            assertThat(item.company()).isEqualTo("SKT");
        });
    }

    @Test
    void 핵심_칸이_틀리거나_본문에_범위_밖_cite가_있으면_완료하지_않는다() {
        Map<String, Map<String, Object>> broken = new LinkedHashMap<>();
        Map<String, Object> wrongLabel = result("SKT", "본문", List.of());
        wrongLabel.put("opinion", Map.of("label", "STRONG_BUY"));
        broken.put("투자의견 라벨", wrongLabel);
        Map<String, Object> wrongProb = result("SKT", "본문", List.of());
        wrongProb.put("targetDirection", Map.of("label", "UP", "probs", Map.of("UP", 1.2)));
        broken.put("확률 범위", wrongProb);
        broken.put("회사", result("KT", "본문", List.of()));
        Map<String, Object> noSummary = result("SKT", "본문", List.of());
        noSummary.remove("summary");
        broken.put("요약 없음", noSummary);
        broken.put("본문 범위 밖", result("SKT", "허용 목록 밖 문서 [doc:99].", List.of(cite("[doc:99]", "ar", "2026-02-11"))));

        broken.forEach((name, bad) -> {
            AnalystViewStartResponse response = service.start(editor, request("SKT", "ir", "ar", "t1"), "web");
            ai.status = succeeded(bad);
            assertThat(failsAfterRetries(response.jobId())).as(name).isTrue();
            assertThat(service.get(viewer, response.analystViewId()).result()).as(name).isNull();
        });
    }

    @Test
    void 목록과_조회는_권한이_없으면_K001_없는_실행은_C002() {
        AnalystViewStartResponse response = service.start(owner, request("SKT", "ir"), "web");
        Long outsider = IDS.incrementAndGet();

        assertThatThrownBy(() -> service.list(outsider, canvasId))
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        assertThatThrownBy(() -> service.get(outsider, response.analystViewId()))
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        assertThatThrownBy(() -> service.get(viewer, 999_999_999L))
                .extracting("errorCode").isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
        AnalystViewResponse running = service.get(viewer, response.analystViewId());
        assertThat(running.result()).isNull();
        assertThat(running.droppedCiteCount()).isNull();
        assertThat(service.list(viewer, canvasId)).singleElement().satisfies(item -> {
            assertThat(item.title()).isNull();
            assertThat(item.opinion()).isNull();
        });
    }

    /** 결과 저장 실패는 다음 조회에서 다시 시도하고 한도(테스트는 2번)에서 실패로 끝낸다. */
    private boolean failsAfterRetries(Long jobId) {
        JobStatus last = null;
        for (int i = 0; i < 5 && last != JobStatus.FAILED; i++) {
            last = jobService.getJob(jobId).status();
        }
        return last == JobStatus.FAILED;
    }

    private static Map<String, Object> result(String company, String body, List<Map<String, Object>> cites) {
        Map<String, Object> summary = new LinkedHashMap<>();
        summary.put("title", "B2B 성장 속 비용 관리 주목");
        summary.put("body", body);
        summary.put("cites", cites);
        Map<String, Object> r = new LinkedHashMap<>();
        r.put("schemaVersion", 1);
        r.put("company", company);
        r.put("opinion", Map.of("label", "BUY", "probs", Map.of("BUY", 0.82, "HOLD", 0.17, "SELL", 0.01)));
        r.put("targetDirection", Map.of("label", "KEEP", "probs", Map.of("UP", 0.21, "KEEP", 0.74, "DOWN", 0.05)));
        r.put("currentPrice", Map.of("value", 52300, "unit", "원", "date", "2026-03-31"));
        r.put("agenda", List.of(Map.of("keyword", "감가상각비", "weight", 0.155)));
        r.put("evidenceTypes", List.of(Map.of("type", "segment", "name", "사업부", "prob", 0.69)));
        r.put("summary", summary);
        r.put("evidenceCardIds", List.of());
        r.put("meta", new LinkedHashMap<>(Map.of("warnings", List.of(), "missingInputs", List.of("잠정실적"))));
        return r;
    }

    private static JobStatusResponse succeeded(Map<String, Object> result) {
        return new JobStatusResponse("ext-a", AiJobStatus.SUCCEEDED, result, null);
    }

    private static Map<String, Object> cite(String cite, String cardId, String publishedDate) {
        Map<String, Object> c = new LinkedHashMap<>();
        c.put("cite", cite);
        c.put("cardId", cardId);
        c.put("publishedDate", publishedDate);
        return c;
    }

    private static Map<String, Object> card(String id, String kind, Object... fields) {
        Map<String, Object> c = new LinkedHashMap<>();
        for (int i = 0; i < fields.length; i += 2) {
            c.put((String) fields[i], fields[i + 1]);
        }
        c.put("id", id);
        c.put("kind", kind);
        return c;
    }

    private static Map<String, Object> link(String source, String target) {
        Map<String, Object> l = new LinkedHashMap<>();
        l.put("id", source + "-" + target);
        l.put("source", source);
        l.put("target", target);
        l.put("memo", null);
        return l;
    }

    /** 재무 데이터 판 행. 다른 테스트의 활성 판 조회에 끼지 않게 비활성으로 둔다(활성 여부는 목이 정한다). */
    private DataVersion savedDataVersion() {
        Long jobId = jobRepository.save(Job.create(JobType.DATA_SYNC)).getId();
        Long runId = syncRunRepository.save(DataSyncRun.dartXbrl(jobId, null)).getId();
        DataVersion v = DataVersion.activeOf(runId, "duckdb/finance-av.duckdb", null);
        v.deactivate();
        return dataVersionRepository.save(v);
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
    }

    /** 권한과 캔버스 상태를 정할 수 있는 canvas 서비스 대역. */
    static class FakeCanvas implements CanvasClient {
        final Map<Long, String> roles = new java.util.concurrent.ConcurrentHashMap<>();
        volatile String quarter;
        volatile List<Map<String, Object>> cards;
        volatile List<Map<String, Object>> links;

        void reset(String quarter, List<Map<String, Object>> cards, List<Map<String, Object>> links) {
            roles.clear();
            this.quarter = quarter;
            this.cards = cards;
            this.links = links;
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
            return new CanvasSnapshotResponse(canvasId, quarter, 120L, cards, links, List.of());
        }
    }

    /** 시작 요청을 기록하고 실패·상태를 정할 수 있는 ai 서비스 대역. */
    static class FakeAi implements PythonAiClient {
        volatile AnalystViewRequest started;
        volatile RuntimeException startError;
        volatile JobStatusResponse status;

        void reset() {
            started = null;
            startError = null;
            status = null;
        }

        @Override
        public JobStartResponse startAnalystView(AnalystViewRequest request) {
            started = request;
            if (startError != null) {
                throw startError;
            }
            return new JobStartResponse("ext-a-" + request.analystViewRunId());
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
        public JobStatusResponse getJobStatus(JobType jobType, String jobId) {
            return status != null ? status : new JobStatusResponse(jobId, AiJobStatus.RUNNING, null, null);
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
