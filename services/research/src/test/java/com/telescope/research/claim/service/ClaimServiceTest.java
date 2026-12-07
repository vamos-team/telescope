package com.telescope.research.claim.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.claim.dto.ClaimResponse;
import com.telescope.research.claim.dto.ClaimStartRequest;
import com.telescope.research.claim.dto.ClaimStartResponse;
import com.telescope.research.claim.dto.ClaimSummaryResponse;
import com.telescope.research.claim.entity.ClaimRun;
import com.telescope.research.claim.repository.ClaimRunRepository;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.AnalysisDocument;
import com.telescope.research.document.service.DocumentService;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.infra.canvas.CanvasSnapshotResponse;
import com.telescope.research.infra.python.AiCallFailedException;
import com.telescope.research.infra.python.AiJobStatus;
import com.telescope.research.infra.python.AnalysisRequest;
import com.telescope.research.infra.python.ClaimRequest;
import com.telescope.research.infra.python.DataSyncRequest;
import com.telescope.research.infra.python.DocumentPreparationRequest;
import com.telescope.research.infra.python.JobStartResponse;
import com.telescope.research.infra.python.JobStatusResponse;
import com.telescope.research.infra.python.PredictionRequest;
import com.telescope.research.infra.python.PythonAiClient;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobRepository;
import com.telescope.research.job.service.JobService;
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
import java.util.concurrent.atomic.AtomicLong;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;

/**
 * 주장 만들기(#498): 시작 순서(입력 확인 → 권한 → 캔버스 상태 → 기준 시점·허용 문서 → 실행·작업 저장 → ai 시작),
 * 결과의 근거 재확인 저장, 목록·조회 권한. 실제 PostgreSQL에 커밋되는 상태로 확인한다.
 */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, ClaimService.class, ClaimResultHandler.class,
        JobService.class, ClaimServiceTest.TestBeans.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class ClaimServiceTest {

    private static final AtomicLong IDS = new AtomicLong(9000);
    private static final Map<String, Object> TABLE = Map.of("id", "t1", "kind", "table",
            "tableId", "SKT_2026Q1_is", "rows", List.of(3, 5), "cols", List.of(0, 1));
    private static final Map<String, Object> OTHER = Map.of("id", "t2", "kind", "table",
            "tableId", "KT_2026Q1_is", "rows", List.of(1), "cols", List.of(0));
    private static final Map<String, Object> MEMO = Map.of("id", "m1", "kind", "memo", "text", "메모");

    @Autowired ClaimService claimService;
    @Autowired ClaimRunRepository runRepository;
    @Autowired JobRepository jobRepository;
    @Autowired JobService jobService;
    @Autowired FakeCanvas canvas;
    @Autowired FakeAi ai;
    @Autowired DocumentService documentService;
    @Autowired DataSyncService dataSyncService;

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
        canvas.reset("2026년 1분기", List.of(TABLE, OTHER, MEMO));
        canvas.roles.put(owner, "owner");
        canvas.roles.put(editor, "edit");
        canvas.roles.put(viewer, "view");
        ai.reset();
        Mockito.reset(documentService, dataSyncService);
        when(documentService.analysisDocuments(any(), any(), any())).thenReturn(
                List.of(new AnalysisDocument(17L, 41L, "SKT", LocalDate.of(2026, 2, 10), null)));
        when(dataSyncService.activeVersion()).thenReturn(Optional.empty());
    }

    private ClaimStartRequest request(List<String> cards, String prompt) {
        return new ClaimStartRequest(canvasId, cards, prompt);
    }

    @Test
    void 편집_권한자가_시작하면_입력을_고정해_저장하고_ai에_보낸다() {
        ClaimStartResponse response = claimService.start(editor, request(List.of("t1", "m1"), "  SKT 수익성 개선 주장  "));

        ClaimRun run = runRepository.findById(response.claimId()).orElseThrow();
        assertThat(run.getJobId()).isEqualTo(response.jobId());
        assertThat(run.getAsOfDate()).isEqualTo(LocalDate.of(2026, 3, 31));
        assertThat(run.getUserPrompt()).isEqualTo("SKT 수익성 개선 주장");
        assertThat(run.getSelectedCardIds()).contains("t1").contains("m1");
        assertThat(run.getAllowedDocumentVersionIds()).contains("41");
        assertThat(run.getRequestedBy()).isEqualTo(editor);
        assertThat(jobRepository.findById(response.jobId()).orElseThrow().getJobType()).isEqualTo(JobType.CLAIM);
        assertThat(jobRepository.findById(response.jobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.RUNNING);

        ClaimRequest sent = ai.started;
        assertThat(sent.claimRunId()).isEqualTo(run.getId().toString());
        assertThat(sent.asOfDate()).isEqualTo(LocalDate.of(2026, 3, 31));
        assertThat(sent.userPrompt()).isEqualTo("SKT 수익성 개선 주장");
        assertThat(sent.selectedCardIds()).containsExactly("t1", "m1");
        assertThat(sent.allowedDocuments()).extracting(d -> d.documentVersionId()).containsExactly("41");
        assertThat(sent.canvas().cards()).hasSize(3);  // 캔버스 전체를 싣는다(비교 카드 원본을 agent가 찾게)
        assertThat(sent.dataVersion()).isNull();
    }

    @Test
    void 보기_권한이면_K002_권한이_없으면_K001이고_아무것도_만들지_않는다() {
        assertThatThrownBy(() -> claimService.start(viewer, request(List.of("t1"), "주장")))
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_EDIT_DENIED);
        assertThatThrownBy(() -> claimService.start(IDS.incrementAndGet(), request(List.of("t1"), "주장")))
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        assertThat(ai.started).isNull();
        assertThat(runRepository.findByCanvasIdOrderByIdDesc(canvasId)).isEmpty();
    }

    @Test
    void 고른_카드가_캔버스에_없거나_중복이거나_주장_방향이_공백이면_C001() {
        for (ClaimStartRequest bad : List.of(request(List.of("t1", "nope"), "주장"),
                request(List.of("t1", "t1"), "주장"), request(List.of("t1"), "   "))) {
            assertThatThrownBy(() -> claimService.start(editor, bad))
                    .isInstanceOf(BusinessException.class)
                    .extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT);
        }
        assertThat(ai.started).isNull();
    }

    @Test
    void ai_응답을_못_받으면_대기로_두고_다음_조회_때_같은_요청을_다시_보낸다() {
        ai.startError = new AiCallFailedException("응답 없음");
        ClaimStartResponse response = claimService.start(editor, request(List.of("t1"), "주장"));
        assertThat(jobRepository.findById(response.jobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.QUEUED);
        ClaimRequest first = ai.started;

        ai.startError = null;
        assertThat(jobService.getJob(response.jobId()).status()).isEqualTo(JobStatus.RUNNING);
        assertThat(ai.started).isEqualTo(first);
    }

    @Test
    void 끝나면_근거를_다시_확인해_저장하고_보기_권한자도_결과를_본다() {
        ClaimStartResponse response = claimService.start(editor, request(List.of("t1"), "주장"));
        ai.status = new JobStatusResponse("ext-c", AiJobStatus.SUCCEEDED, Map.of(
                "schemaVersion", 1,
                "claim", Map.of(
                        "statement", "SKT 수익성이 개선됐다",
                        "support", List.of(
                                Map.of("text", "고른 표의 값", "cites", List.of("[SKT_2026Q1_is#r3c0]")),
                                Map.of("text", "고르지 않은 표의 값", "cites", List.of("[KT_2026Q1_is#r1c0]"))),
                        "against", List.of(),
                        "gaps", List.of("원인은 확인되지 않는다"),
                        "body", "SKT의 값은 … [SKT_2026Q1_is#r3c0].",
                        "cites", List.of(
                                Map.of("cite", "[SKT_2026Q1_is#r3c0]", "cardId", "t1", "publishedDate", "2026-03-10"),
                                Map.of("cite", "[KT_2026Q1_is#r1c0]", "cardId", "t2", "publishedDate", "2026-03-10"))),
                "meta", Map.of("usedCardIds", List.of("t1"), "warnings", List.of("경고"))), null);

        assertThat(jobService.getJob(response.jobId()).status()).isEqualTo(JobStatus.SUCCEEDED);

        ClaimResponse shown = claimService.get(viewer, response.claimId());
        assertThat(shown.status()).isEqualTo(JobStatus.SUCCEEDED);
        assertThat(shown.droppedCiteCount()).isEqualTo(2);  // cites[]의 KT 하나 + support 항목의 KT 하나
        @SuppressWarnings("unchecked")
        Map<String, Object> claim = (Map<String, Object>) shown.claim();
        assertThat((List<?>) claim.get("support")).hasSize(1);  // 고르지 않은 표만 근거로 단 항목은 빠진다
        assertThat((List<?>) claim.get("cites")).hasSize(1);
        assertThat(shown.warnings()).containsExactly("경고");

        List<ClaimSummaryResponse> listed = claimService.list(viewer, canvasId);
        assertThat(listed).singleElement().satisfies(s -> {
            assertThat(s.statement()).isEqualTo("SKT 수익성이 개선됐다");
            assertThat(s.selectedCardIds()).containsExactly("t1");
        });
    }

    @Test
    void 목록과_조회는_권한이_없으면_K001_없는_실행은_C002() {
        ClaimStartResponse response = claimService.start(owner, request(List.of("t1"), "주장"));
        Long outsider = IDS.incrementAndGet();

        assertThatThrownBy(() -> claimService.list(outsider, canvasId))
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        assertThatThrownBy(() -> claimService.get(outsider, response.claimId()))
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        assertThatThrownBy(() -> claimService.get(viewer, 999_999_999L))
                .extracting("errorCode").isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
        assertThat(claimService.get(viewer, response.claimId()).claim()).isNull();  // 끝나기 전에는 결과가 비어 있다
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
        volatile ClaimRequest started;
        volatile RuntimeException startError;
        volatile JobStatusResponse status;

        void reset() {
            started = null;
            startError = null;
            status = null;
        }

        @Override
        public JobStartResponse startClaim(ClaimRequest request) {
            started = request;
            if (startError != null) {
                throw startError;
            }
            return new JobStartResponse("ext-c");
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
