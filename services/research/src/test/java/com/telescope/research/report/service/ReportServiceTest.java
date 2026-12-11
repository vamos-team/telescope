package com.telescope.research.report.service;

import com.telescope.research.company.service.JpaCompanyCatalog;
import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.datasync.entity.DataSyncRun;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.repository.DataSyncRunRepository;
import com.telescope.research.datasync.repository.DataVersionRepository;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.AnalysisDocument;
import com.telescope.research.document.service.DocumentService;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.infra.canvas.CanvasSnapshotResponse;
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
import com.telescope.research.infra.python.ReportRequest;
import com.telescope.research.infra.python.SummaryRequest;
import com.telescope.research.job.entity.Job;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobRepository;
import com.telescope.research.job.service.JobService;
import com.telescope.research.job.service.JobTransports;
import com.telescope.research.report.dto.ReportResponse;
import com.telescope.research.report.dto.ReportStartRequest;
import com.telescope.research.report.dto.ReportStartResponse;
import com.telescope.research.report.entity.Report;
import com.telescope.research.report.repository.ReportRepository;
import com.telescope.research.report.repository.ReportRunRepository;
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
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicLong;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * 보고서 생성(#830, api-spec.md 7.12): 묶음 다시 계산, 입력 확인, 권한, 판 없이 시작, 진행 중 보고서 돌려주기, 조회.
 * 실제 PostgreSQL에 커밋되는 상태로 확인한다.
 */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, JpaCompanyCatalog.class, ReportService.class, JobService.class,
        JobTransports.class, ReportServiceTest.TestBeans.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class ReportServiceTest {

    private static final AtomicLong IDS = new AtomicLong(83000);
    private static final String CHANGED = "캔버스가 바뀌었습니다. 새로 고친 뒤 다시 골라 주세요.";

    @Autowired ReportService service;
    @Autowired ReportRepository reportRepository;
    @Autowired ReportRunRepository runRepository;
    @Autowired JobRepository jobRepository;
    @Autowired DataSyncRunRepository syncRunRepository;
    @Autowired DataVersionRepository dataVersionRepository;
    @Autowired FakeCanvas canvas;
    @Autowired FakeAi ai;
    @Autowired DocumentService documentService;
    @Autowired DataSyncService dataSyncService;

    Long canvasId;
    Long editor;
    Long viewer;
    DataVersion version;

    @BeforeEach
    void setUp() {
        canvasId = IDS.incrementAndGet();
        editor = IDS.incrementAndGet();
        viewer = IDS.incrementAndGet();
        canvas.reset("2026년 1분기", List.of(
                card("m1", "memo", "text", "SKT 영업이익\n둘째 줄"),
                card("t1", "table", "tableId", "T1", "rows", List.of(5), "cols", List.of(0)),
                card("m2", "memo", "text", "AIDC 계획"),
                card("d1", "doc", "docId", "17"),
                card("m3", "memo", "text", "AI 카드만"),
                card("s1", "summary", "summaryRunId", 3),
                card("t9", "table", "tableId", "T9")),
                List.of(link("m1", "t1"), link("d1", "m2"), link("m3", "s1")));
        canvas.roles.put(editor, "edit");
        canvas.roles.put(viewer, "view");
        ai.reset();
        Mockito.reset(documentService, dataSyncService);
        when(documentService.analysisDocuments(any(), any(), any())).thenReturn(
                List.of(new AnalysisDocument(17L, 41L, "SKT", LocalDate.of(2026, 2, 10), "ir:skt@1")));
        version = savedDataVersion();
        when(dataSyncService.activeVersion()).thenReturn(Optional.of(version));
    }

    private ReportStartRequest request(List<String>... bundles) {
        return new ReportStartRequest(canvasId,
                Arrays.stream(bundles).map(ReportStartRequest.BundleRef::new).toList());
    }

    @Test
    void 묶음마다_실행과_작업을_하나씩_만들고_ai에_보낸다() {
        ReportStartResponse response = service.start(editor, request(List.of("t1", "m1"), List.of("m2", "d1")), "web");

        assertThat(response.runs()).extracting(ReportStartResponse.Run::bundleIndex).containsExactly(0, 1);
        Report report = reportRepository.findById(response.reportId()).orElseThrow();
        assertThat(report.getDataVersionId()).isEqualTo(version.getId());
        assertThat(report.getAsOfDate()).isEqualTo(LocalDate.of(2026, 3, 31));
        assertThat(report.getRequestedBy()).isEqualTo(editor);
        assertThat(runRepository.findByReportIdOrderByBundleIndex(report.getId()))
                .extracting(r -> jobRepository.findById(r.getJobId()).orElseThrow().getJobType())
                .containsExactly(JobType.REPORT, JobType.REPORT);
        assertThat(ai.started).extracting(ReportRequest::bundleName).containsExactly("SKT 영업이익", "AIDC 계획");
        assertThat(ai.started.get(0).bundleCardIds()).containsExactly("m1", "t1");  // 스냅샷 차례
        assertThat(ai.started.get(1).dataVersion().id()).isEqualTo(version.getId());
        assertThat(ai.started.get(1).allowedDocuments()).extracting(d -> d.documentVersionId()).containsExactly("41");
    }

    @Test
    void 묶음이_없거나_다섯_개를_넘으면_거절한다() {
        assertThatThrownBy(() -> service.start(editor, request(), "web"))
                .isInstanceOf(BusinessException.class).hasMessage("보고서를 만들 묶음을 1~5개 골라 주세요.");
        List<String> one = List.of("m1", "t1");
        assertThatThrownBy(() -> service.start(editor, request(one, one, one, one, one, one), "web"))
                .isInstanceOf(BusinessException.class).hasMessage("보고서를 만들 묶음을 1~5개 골라 주세요.");
    }

    @Test
    void 같은_묶음을_두_번_고르면_거절한다() {
        assertThatThrownBy(() -> service.start(editor, request(List.of("m1", "t1"), List.of("t1", "m1")), "web"))
                .isInstanceOf(BusinessException.class).hasMessage("같은 묶음을 두 번 고를 수 없습니다.");
    }

    @Test
    void 계산한_묶음과_다르면_거절한다() {
        assertThatThrownBy(() -> service.start(editor, request(List.of("m1")), "web"))
                .isInstanceOf(BusinessException.class).hasMessage(CHANGED);
        // 근거 카드가 없는 덩어리는 묶음이 아니다
        assertThatThrownBy(() -> service.start(editor, request(List.of("m3", "s1")), "web"))
                .isInstanceOf(BusinessException.class).hasMessage(CHANGED);
        assertThat(ai.started).isEmpty();
    }

    @Test
    void 판이_없어도_시작하고_판_없이_보낸다() {
        when(dataSyncService.activeVersion()).thenReturn(Optional.empty());

        ReportStartResponse response = service.start(editor, request(List.of("m1", "t1")), "web");

        assertThat(reportRepository.findById(response.reportId()).orElseThrow().getDataVersionId()).isNull();
        assertThat(ai.started).singleElement().satisfies(r -> assertThat(r.dataVersion()).isNull());
        verify(documentService).analysisDocuments(eq(canvasId), eq(LocalDate.of(2026, 3, 31)), isNull());
    }

    @Test
    void 같은_묶음으로_진행_중이면_그_보고서를_돌려준다() {
        ReportStartResponse first = service.start(editor, request(List.of("m1", "t1"), List.of("m2", "d1")), "web");
        long jobs = jobRepository.count();

        ReportStartResponse again = service.start(editor, request(List.of("d1", "m2"), List.of("t1", "m1")), "web");

        assertThat(again.reportId()).isEqualTo(first.reportId());
        assertThat(again.runs()).isEqualTo(first.runs());
        assertThat(jobRepository.count()).isEqualTo(jobs);
        assertThat(ai.started).hasSize(2);
        // 묶음 집합이 다르면 새 보고서다
        assertThat(service.start(editor, request(List.of("m1", "t1")), "web").reportId()).isNotEqualTo(first.reportId());
    }

    @Test
    void 보기_권한은_시작할_수_없다() {
        assertThatThrownBy(() -> service.start(viewer, request(List.of("m1", "t1")), "web"))
                .isInstanceOf(BusinessException.class)
                .satisfies(e -> assertThat(((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.CANVAS_EDIT_DENIED));
    }

    @Test
    void 조회는_묶음_차례로_상태와_함께_돌려주고_목록은_최근_순이다() {
        ReportStartResponse older = service.start(editor, request(List.of("m2", "d1")), "web");
        ReportStartResponse newer = service.start(editor, request(List.of("m2", "d1"), List.of("m1", "t1")), "stela");

        ReportResponse got = service.get(viewer, newer.reportId());

        assertThat(got.canvasId()).isEqualTo(canvasId);
        assertThat(got.createdSource()).isEqualTo("stela");
        assertThat(got.runs()).extracting(ReportResponse.Run::bundleIndex).containsExactly(0, 1);
        assertThat(got.runs()).extracting(ReportResponse.Run::bundleName).containsExactly("AIDC 계획", "SKT 영업이익");
        assertThat(got.runs().get(1).bundleCardIds()).containsExactly("m1", "t1");
        assertThat(got.runs()).allSatisfy(r -> {
            assertThat(r.status()).isNotNull();
            assertThat(r.result()).isNull();
        });
        assertThat(service.list(viewer, canvasId)).extracting(i -> i.reportId())
                .containsExactly(newer.reportId(), older.reportId());
        assertThatThrownBy(() -> service.get(IDS.incrementAndGet(), newer.reportId()))
                .isInstanceOf(BusinessException.class);
        assertThatThrownBy(() -> service.get(viewer, -1L))
                .isInstanceOf(BusinessException.class)
                .satisfies(e -> assertThat(((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.RESOURCE_NOT_FOUND));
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
        return l;
    }

    /** 재무 데이터 판 행. 다른 테스트의 활성 판 조회에 끼지 않게 비활성으로 둔다(활성 여부는 목이 정한다). */
    private DataVersion savedDataVersion() {
        Long jobId = jobRepository.save(Job.create(JobType.DATA_SYNC)).getId();
        Long runId = syncRunRepository.save(DataSyncRun.dartXbrl(jobId, null)).getId();
        DataVersion v = DataVersion.activeOf(runId, "duckdb/finance-rp.duckdb", null);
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

    /** 보고서 시작 요청을 기록하는 ai 서비스 대역. 다른 작업은 받지 않는다. */
    static class FakeAi implements PythonAiClient {
        final List<ReportRequest> started = new CopyOnWriteArrayList<>();
        volatile JobStatusResponse status;

        void reset() {
            started.clear();
            status = null;
        }

        @Override
        public JobStartResponse startReport(ReportRequest request) {
            started.add(request);
            return new JobStartResponse("ext-r-" + request.reportRunId());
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
        public JobStartResponse startAnalystInsight(AnalystInsightRequest request) {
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
