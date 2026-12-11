package com.telescope.research.analysis.service;

import com.telescope.research.company.service.JpaCompanyCatalog;
import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.analysis.dto.AnalysisChartScope;
import com.telescope.research.analysis.dto.AnalysisResponse;
import com.telescope.research.analysis.dto.AnalysisSource;
import com.telescope.research.analysis.dto.AnalysisStartRequest;
import com.telescope.research.analysis.dto.AnalysisStartResponse;
import com.telescope.research.analysis.dto.AnalysisSummaryResponse;
import com.telescope.research.analysis.dto.QuestionResult;
import com.telescope.research.analysis.entity.AnalysisRun;
import com.telescope.research.analysis.entity.AnalysisRunDocument;
import com.telescope.research.analysis.repository.AnalysisRunDocumentRepository;
import com.telescope.research.analysis.repository.AnalysisRunRepository;
import com.telescope.research.datasync.entity.DataSyncRun;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.repository.DataSyncRunRepository;
import com.telescope.research.datasync.repository.DataVersionRepository;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.AnalysisDocument;
import com.telescope.research.document.entity.Document;
import com.telescope.research.document.entity.DocumentVersion;
import com.telescope.research.document.repository.DocumentRepository;
import com.telescope.research.document.repository.DocumentVersionRepository;
import com.telescope.research.document.service.DocumentService;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.infra.canvas.CanvasSnapshotResponse;
import com.telescope.research.infra.python.AiCallFailedException;
import com.telescope.research.infra.python.AiCallRejectedException;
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
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.when;

/**
 * 분석 시작 순서(권한 → 캔버스 상태 → 기준 시점·허용 문서·재무 데이터 판 → 실행·작업 저장 → ai 시작)와 실패 처리.
 * 실제 PostgreSQL에 커밋되는 상태로 확인한다. canvas·ai 서비스는 가짜로, 문서·적재 기능은 목으로 대신한다.
 */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, JpaCompanyCatalog.class, AnalysisService.class, JobService.class, JobTransports.class,
        AnalysisServiceTest.TestBeans.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class AnalysisServiceTest {

    private static final AtomicLong IDS = new AtomicLong(5000);
    private static final Map<String, Object> TABLE_CARD = Map.of("id", "t1", "kind", "table",
            "tableId", "SKT_2026Q1_is", "rows", List.of(3, 5), "cols", List.of(0, 1));

    @Autowired AnalysisService analysisService;
    @Autowired AnalysisRunRepository runRepository;
    @Autowired AnalysisRunDocumentRepository runDocumentRepository;
    @Autowired JobRepository jobRepository;
    @Autowired JobService jobService;
    @Autowired FakeCanvas canvas;
    @Autowired FakeAi ai;
    @Autowired DocumentService documentService;
    @Autowired DataSyncService dataSyncService;
    @Autowired DocumentRepository documentRepository;
    @Autowired DocumentVersionRepository versionRepository;
    @Autowired DataSyncRunRepository syncRunRepository;
    @Autowired DataVersionRepository dataVersionRepository;
    @Autowired TransactionTemplate tx;
    @Autowired QuestionResults questionResults;
    @Autowired EvaluationResults evaluationResults;

    Long canvasId;
    Long owner;
    Long editor;
    Long viewer;
    AnalysisDocument document;

    @BeforeEach
    void setUp() {
        canvasId = IDS.incrementAndGet();
        owner = IDS.incrementAndGet();
        editor = IDS.incrementAndGet();
        viewer = IDS.incrementAndGet();
        canvas.reset(canvasId, "2026년 1분기");
        canvas.roles.put(owner, "owner");
        canvas.roles.put(editor, "edit");
        canvas.roles.put(viewer, "view");
        ai.reset();
        Mockito.reset(documentService, dataSyncService, questionResults, evaluationResults);
        when(questionResults.of(any())).thenReturn(QuestionResult.NONE);
        when(evaluationResults.of(any())).thenReturn(null);
        document = savedDocument();
        when(documentService.analysisDocuments(any(), any(), any())).thenReturn(List.of(document));
        when(dataSyncService.activeVersion()).thenReturn(Optional.empty());
    }

    @Test
    void 편집_권한자가_시작하면_입력을_고정해_저장하고_분석을_시작한다() {
        DataVersion version = savedDataVersion("duckdb/finance-7.duckdb");
        when(dataSyncService.activeVersion()).thenReturn(Optional.of(version));

        AnalysisStartResponse response = analysisService.start(editor,
                new AnalysisStartRequest(canvasId, "  설비투자 위주로  "));

        AnalysisRun run = runRepository.findById(response.analysisId()).orElseThrow();
        assertThat(run.getJobId()).isEqualTo(response.jobId());
        assertThat(run.getCanvasId()).isEqualTo(canvasId);
        assertThat(run.getCanvasLastSeq()).isEqualTo(120L);
        assertThat(run.getAsOfDate()).isEqualTo(LocalDate.of(2026, 3, 31));
        assertThat(run.getDataVersionId()).isEqualTo(version.getId());
        assertThat(run.getRequestedBy()).isEqualTo(editor);
        assertThat(run.getUserInput()).isEqualTo("설비투자 위주로");
        assertThat(run.getCanvasSnapshot()).contains("SKT_2026Q1_is").contains("2026년 1분기");
        assertThat(run.getCanvasWarnings()).contains("원본 카드가 없습니다");
        assertThat(run.getResult()).isNull();
        assertThat(runDocumentRepository.findByAnalysisRunId(run.getId()))
                .extracting(AnalysisRunDocument::getDocumentVersionId, AnalysisRunDocument::getRole)
                .containsExactly(org.assertj.core.groups.Tuple.tuple(document.documentVersionId(), AnalysisRunDocument.Role.EVIDENCE));
        // 공용 문서는 요청에 실은 판의 목록에서 고른다(#288)
        Mockito.verify(documentService).analysisDocuments(eq(canvasId), eq(LocalDate.of(2026, 3, 31)), eq(version.getId()));

        AnalysisRequest sent = ai.started;
        assertThat(sent.analysisRunId()).isEqualTo(run.getId().toString());
        assertThat(sent.asOfDate()).isEqualTo(LocalDate.of(2026, 3, 31));
        assertThat(sent.userInput()).isEqualTo("설비투자 위주로");
        assertThat(sent.dataVersion().id()).isEqualTo(version.getId());
        assertThat(sent.dataVersion().duckdbPath()).isEqualTo("duckdb/finance-7.duckdb");
        assertThat(sent.allowedDocuments()).singleElement().satisfies(d -> {
            assertThat(d.documentId()).isEqualTo(document.documentId().toString());
            assertThat(d.documentVersionId()).isEqualTo(document.documentVersionId().toString());
        });
        assertThat(sent.canvas().cards()).containsExactly(TABLE_CARD);
        assertThat(sent.canvas().quarter()).isEqualTo("2026년 1분기");

        Job job = jobRepository.findById(response.jobId()).orElseThrow();
        assertThat(job.getJobType()).isEqualTo(JobType.ANALYSIS);
        assertThat(job.getStatus()).isEqualTo(JobStatus.RUNNING);
        assertThat(job.getExternalJobId()).isEqualTo("ext-a");
    }

    @Test
    void 소유자도_시작할_수_있고_재무_데이터_판과_검토_기준이_없으면_비워_보낸다() {
        AnalysisStartResponse response = analysisService.start(owner, new AnalysisStartRequest(canvasId, "   "));

        AnalysisRun run = runRepository.findById(response.analysisId()).orElseThrow();
        assertThat(run.getDataVersionId()).isNull();
        assertThat(run.getUserInput()).isNull();
        assertThat(ai.started.dataVersion()).isNull();
        assertThat(ai.started.userInput()).isNull();
    }

    @Test
    void 보기_권한이면_K002이고_아무것도_만들지_않는다() {
        long before = runRepository.count();

        assertThatThrownBy(() -> analysisService.start(viewer, new AnalysisStartRequest(canvasId, null)))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_EDIT_DENIED);
        assertThat(runRepository.count()).isEqualTo(before);
        assertThat(ai.started).isNull();
    }

    @Test
    void 권한이_없으면_K001() {
        assertThatThrownBy(() -> analysisService.start(IDS.incrementAndGet(), new AnalysisStartRequest(canvasId, null)))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
    }

    @Test
    void 캔버스_분기_형식이_다르면_C999이고_아무것도_만들지_않는다() {
        canvas.quarter = "2026Q1";
        long before = runRepository.count();

        assertThatThrownBy(() -> analysisService.start(editor, new AnalysisStartRequest(canvasId, null)))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.INTERNAL_SERVER_ERROR);
        assertThat(runRepository.count()).isEqualTo(before);
    }

    @Test
    void ai가_거절하면_실행은_남고_작업은_그_사유로_실패한다() {
        ai.startError = new AiCallRejectedException("요청 형식이 올바르지 않습니다.");

        AnalysisStartResponse response = analysisService.start(editor, new AnalysisStartRequest(canvasId, null));

        assertThat(runRepository.findById(response.analysisId())).isPresent();
        Job job = jobRepository.findById(response.jobId()).orElseThrow();
        assertThat(job.getStatus()).isEqualTo(JobStatus.FAILED);
        assertThat(job.getErrorMessage()).isEqualTo("요청 형식이 올바르지 않습니다.");
    }

    @Test
    void ai_응답을_못_받으면_대기로_두고_다음_조회_때_같은_요청을_다시_보낸다() {
        ai.startError = new AiCallFailedException("ai 서비스가 응답하지 않습니다.");

        AnalysisStartResponse response = analysisService.start(editor, new AnalysisStartRequest(canvasId, "기준"));

        assertThat(jobRepository.findById(response.jobId()).orElseThrow().getStatus()).isEqualTo(JobStatus.QUEUED);
        AnalysisRequest first = ai.started;

        // 다시 보내기 전에 입력이 바뀌어도(캔버스 분기·허용 문서·재무 데이터 판) 저장한 처음 요청을 그대로 보낸다
        canvas.quarter = "2026년 2분기";
        when(documentService.analysisDocuments(any(), any(), any())).thenReturn(List.of());
        when(dataSyncService.activeVersion()).thenReturn(Optional.of(savedDataVersion("duckdb/finance-9.duckdb")));
        ai.startError = null;
        assertThat(jobService.getJob(response.jobId()).status()).isEqualTo(JobStatus.RUNNING);
        assertThat(ai.started).isEqualTo(first);
        assertThat(ai.started.asOfDate()).isEqualTo(LocalDate.of(2026, 3, 31));
        assertThat(ai.started.allowedDocuments()).hasSize(1);
        assertThat(ai.started.dataVersion()).isNull();
        assertThat(ai.started.analysisRunId()).isEqualTo(response.analysisId().toString());
    }

    @Test
    void 목록은_보기_권한자도_최근_것부터_보고_권한이_없으면_K001() {
        Long first = analysisService.start(editor, new AnalysisStartRequest(canvasId, null)).analysisId();
        Long second = analysisService.start(owner, new AnalysisStartRequest(canvasId, "두 번째")).analysisId();

        assertThat(analysisService.list(viewer, canvasId))
                .extracting(AnalysisSummaryResponse::id, AnalysisSummaryResponse::requestedBy,
                        AnalysisSummaryResponse::status)
                .containsExactly(org.assertj.core.groups.Tuple.tuple(second, owner, JobStatus.RUNNING),
                        org.assertj.core.groups.Tuple.tuple(first, editor, JobStatus.RUNNING));
        assertThatThrownBy(() -> analysisService.list(IDS.incrementAndGet(), canvasId))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
    }

    @Test
    void 하나는_끝나기_전에는_결과가_비어_있고_끝나면_검토_결과와_경고를_합쳐_보인다() {
        Long id = analysisService.start(editor, new AnalysisStartRequest(canvasId, null)).analysisId();

        AnalysisResponse running = analysisService.get(viewer, id);
        assertThat(running.status()).isEqualTo(JobStatus.RUNNING);
        // 질문을 만든 적이 없으면 화면이 "질문 대기"로 보도록 null(#219)
        assertThat(running.questions()).isNull();
        assertThat(running.assumptions()).isNull();
        assertThat(running.missingInputs()).isNull();
        assertThat(running.evaluation()).isNull();
        assertThat(running.review()).isNull();
        assertThat(running.droppedCiteCount()).isNull();
        assertThat(running.warnings()).containsExactly("비교 카드 c9의 원본 카드가 없습니다.");

        tx.executeWithoutResult(status -> runRepository.findById(id).orElseThrow().complete("""
                {"schemaVersion": 1, "review": {"overall": {"verdict": "보통", "text": "총평"}},
                 "meta": {"warnings": ["재무 데이터 판이 없어 공시 표 카드를 펼치지 않았습니다.", "비교 카드 c9의 원본 카드가 없습니다."],
                          "skippedCards": [{"cardId": "t1", "reason": "NO_DATA_VERSION"}], "droppedCites": 1,
                          "blankedTexts": ["insights.moves.ai"]}}""", 2));

        when(questionResults.of(id)).thenReturn(new QuestionResult(Map.of("title", "리포트"),
                List.of(Map.of("id", "q1", "q", "질문")), List.of(), List.of("주가")));
        when(evaluationResults.of(id)).thenReturn(Map.of("schemaVersion", 1, "matches", List.of()));
        AnalysisResponse done = analysisService.get(viewer, id);
        // 예측 평가(#289)는 평가 기능이 고른 가장 최근 성공 결과를 그대로 싣는다
        assertThat(done.evaluation()).isEqualTo(Map.of("schemaVersion", 1, "matches", List.of()));
        assertThat(done.report()).isEqualTo(Map.of("title", "리포트"));
        assertThat(done.questions()).containsExactly(Map.of("id", "q1", "q", "질문"));
        assertThat(done.assumptions()).isEmpty();
        assertThat(done.missingInputs()).containsExactly("주가");
        assertThat(done.review()).isEqualTo(Map.of("overall", Map.of("verdict", "보통", "text", "총평")));
        assertThat(done.droppedCiteCount()).isEqualTo(2);
        assertThat(done.warnings()).containsExactly("비교 카드 c9의 원본 카드가 없습니다.",
                "재무 데이터 판이 없어 공시 표 카드를 펼치지 않았습니다.");
        assertThat(done.skippedCards()).containsExactly(Map.of("cardId", "t1", "reason", "NO_DATA_VERSION"));
        assertThat(done.asOfDate()).isEqualTo(LocalDate.of(2026, 3, 31));
    }

    @Test
    void 하나는_없으면_C002이고_권한이_없으면_K001() {
        Long id = analysisService.start(editor, new AnalysisStartRequest(canvasId, null)).analysisId();

        assertThatThrownBy(() -> analysisService.get(viewer, 999_999_999L))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
        assertThatThrownBy(() -> analysisService.get(IDS.incrementAndGet(), id))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
    }

    @Test
    void 질문_생성용_분석은_끝나기_전엔_결과가_없고_끝나면_검토_결과와_허용_문서를_준다() {
        Long id = analysisService.start(editor, new AnalysisStartRequest(canvasId, null)).analysisId();

        AnalysisSource running = analysisService.source(id);
        assertThat(running.status()).isEqualTo(JobStatus.RUNNING);
        assertThat(running.review()).isNull();
        assertThat(running.canvasId()).isEqualTo(canvasId);
        assertThat(running.documentVersionIds()).containsExactly(document.documentVersionId());

        tx.executeWithoutResult(status -> runRepository.findById(id).orElseThrow()
                .complete("{\"schemaVersion\": 1, \"review\": {\"claims\": []}}", 0));
        assertThat(analysisService.source(id).review()).isEqualTo(Map.of("claims", List.of()));
        assertThatThrownBy(() -> analysisService.source(999_999_999L))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
    }

    @Test
    void 분석의_캔버스를_돌려주고_없으면_C002() {
        Long id = analysisService.start(editor, new AnalysisStartRequest(canvasId, null)).analysisId();

        assertThat(analysisService.canvasIdOf(id)).isEqualTo(canvasId);
        assertThatThrownBy(() -> analysisService.canvasIdOf(999_999_999L))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
    }

    @Test
    void 분석_당시_차트_범위는_시작할_때_고정한_판과_기준_시점이고_보기_권한자만_본다() {
        DataVersion version = savedDataVersion("duckdb/finance-31.duckdb");
        when(dataSyncService.activeVersion()).thenReturn(Optional.of(version));
        Long id = analysisService.start(editor, new AnalysisStartRequest(canvasId, null)).analysisId();
        // 분석 뒤 활성 판이 바뀌어도 분석이 고정한 판을 준다
        when(dataSyncService.activeVersion()).thenReturn(Optional.of(savedDataVersion("duckdb/finance-32.duckdb")));

        AnalysisChartScope scope = analysisService.chartScope(viewer, id);
        assertThat(scope.dataVersionId()).isEqualTo(version.getId());
        assertThat(scope.asOfDate()).isEqualTo(LocalDate.of(2026, 3, 31));

        assertThatThrownBy(() -> analysisService.chartScope(IDS.incrementAndGet(), id))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        assertThatThrownBy(() -> analysisService.chartScope(viewer, 999_999_999L))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
    }

    @Test
    void 판_없이_시작한_분석의_차트_범위는_판이_비어_있다() {
        when(dataSyncService.activeVersion()).thenReturn(Optional.empty());
        Long id = analysisService.start(editor, new AnalysisStartRequest(canvasId, null)).analysisId();

        assertThat(analysisService.chartScope(owner, id).dataVersionId()).isNull();
    }

    /** 허용 문서로 쓸 실제 문서 버전(FK 때문에 행이 있어야 한다). */
    private AnalysisDocument savedDocument() {
        Document doc = documentRepository.save(Document.upload("SKT", "근거"));
        Long jobId = jobRepository.save(Job.create(JobType.DOCUMENT_PREPARATION)).getId();
        DocumentVersion version = versionRepository.save(DocumentVersion.upload(
                doc, jobId, owner, canvasId, LocalDate.of(2026, 2, 10), "k-" + jobId));
        return new AnalysisDocument(doc.getId(), version.getId(), "SKT", LocalDate.of(2026, 2, 10), null);
    }

    /** 재무 데이터 판 행. 다른 테스트의 활성 판 조회에 끼지 않게 비활성으로 둔다(활성 여부는 목이 정한다). */
    private DataVersion savedDataVersion(String path) {
        Long jobId = jobRepository.save(Job.create(JobType.DATA_SYNC)).getId();
        Long runId = syncRunRepository.save(DataSyncRun.dartXbrl(jobId, null)).getId();
        DataVersion version = DataVersion.activeOf(runId, path, null);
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
        QuestionResults questionResults() {
            return Mockito.mock(QuestionResults.class);
        }

        @Bean
        EvaluationResults evaluationResults() {
            return Mockito.mock(EvaluationResults.class);
        }
    }

    /** 권한과 캔버스 상태를 정할 수 있는 canvas 서비스 대역. 운영은 HttpCanvasClient. */
    static class FakeCanvas implements CanvasClient {
        final Map<Long, String> roles = new java.util.concurrent.ConcurrentHashMap<>();
        volatile Long canvasId;
        volatile String quarter;

        void reset(Long canvasId, String quarter) {
            roles.clear();
            this.canvasId = canvasId;
            this.quarter = quarter;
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
            return new CanvasSnapshotResponse(canvasId, quarter, 120L, List.of(TABLE_CARD), List.of(),
                    List.of("비교 카드 c9의 원본 카드가 없습니다."));
        }
    }

    /** 시작 요청을 기록하고 실패를 정할 수 있는 ai 서비스 대역. */
    static class FakeAi implements PythonAiClient {
        volatile AnalysisRequest started;
        volatile RuntimeException startError;

        void reset() {
            started = null;
            startError = null;
        }

        @Override
        public JobStartResponse startAnalysis(AnalysisRequest request) {
            started = request;
            if (startError != null) {
                throw startError;
            }
            return new JobStartResponse("ext-a");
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

        @Override
        public JobStatusResponse getJobStatus(JobType jobType, String jobId) {
            return new JobStatusResponse(jobId, com.telescope.research.infra.python.AiJobStatus.RUNNING, null, null);
        }
    }
}
