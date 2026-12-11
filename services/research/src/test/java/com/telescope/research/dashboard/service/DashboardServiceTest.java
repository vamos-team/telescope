package com.telescope.research.dashboard.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.company.TestCompanies;
import com.telescope.research.analysis.dto.AnalysisChartScope;
import com.telescope.research.analysis.service.AnalysisService;
import com.telescope.research.dashboard.dto.ChartRequest;
import com.telescope.research.dashboard.dto.ChartSpecResponse;
import com.telescope.research.dashboard.dto.DashboardQuery;
import com.telescope.research.dashboard.dto.DashboardResponse;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.filing.service.FilingService;
import com.telescope.research.infra.retrieval.RetrievalClient;
import com.telescope.research.infra.retrieval.RetrievalVersion;
import com.telescope.research.infra.retrieval.RetrievalVersionNotFoundException;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.stream.Stream;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.Mockito.*;

class DashboardServiceTest {
    private static final List<String> DEFAULT = List.of("SKT", "KT", "LGU+");
    private static final DashboardQuery SCREEN = new DashboardQuery(null, null, "2021", "2026");
    private static final Long USER = 7L;
    private static final LocalDate AS_OF = LocalDate.of(2025, 9, 30);

    private final DataSyncService dataSync = mock(DataSyncService.class);
    private final RetrievalClient retrieval = mock(RetrievalClient.class);
    private final AnalysisService analyses = mock(AnalysisService.class);
    private final DashboardService service = new DashboardService(dataSync, retrieval, analyses, TestCompanies.seed());

    @Test
    void 연간_기간_안의_분기는_유효하고_동일_판으로_요청한다() {
        RetrievalVersion version = activate(3L);
        service.get(new DashboardQuery(null, "rev", "2025", "2025Q1"));
        verify(retrieval).metrics(version, DEFAULT, List.of("rev"), "2025", "2025Q1");
        verify(dataSync, times(1)).activeVersion();
    }

    @Test
    void 공개_수치_조회는_고른_회사와_계정만_활성_판으로_요청한다() {
        RetrievalVersion version = activate(3L);
        service.metrics(new com.telescope.research.dashboard.dto.FinancialMetricsQuery("SKT, KT", "rev,op", "2025Q1", "2025"));
        verify(retrieval).metrics(version, List.of("SKT", "KT"), List.of("rev", "op"), "2025Q1", "2025");
    }

    @Test
    void 공개_수치_조회도_역전된_기간과_빈_항목은_C001() {
        for (var bad : List.of(new com.telescope.research.dashboard.dto.FinancialMetricsQuery("SKT", "rev", "2026", "2025"),
                new com.telescope.research.dashboard.dto.FinancialMetricsQuery("SKT,", "rev", null, null))) {
            assertThatThrownBy(() -> service.metrics(bad)).extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT);
        }
        verifyNoInteractions(retrieval);
    }

    @Test
    void 계정_키_목록은_판과_상관없이_retrieval_것을_그대로_준다() {
        var keys = List.of(new com.telescope.research.dashboard.dto.MetricKeyResponse("rev", "매출(영업수익)", "flow", true, List.of("SKT")));
        when(retrieval.metricKeys()).thenReturn(keys);
        assertThat(service.metricKeys()).isEqualTo(keys);
        verifyNoInteractions(dataSync);
    }

    @Test
    void 역전된_기간은_활성판을_읽기_전에_거절한다() {
        assertThatThrownBy(() -> service.get(new DashboardQuery(null, null, "2026Q1", "2025")))
                .extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT);
        verifyNoInteractions(dataSync, retrieval);
    }

    @Test
    void 기본_조회는_판마다_한_번만_받고_새_판이면_다시_받는다() {
        RetrievalVersion old = activate(3L);
        when(retrieval.metrics(old, DEFAULT, null, null, null)).thenReturn(response("2025"));
        service.get(SCREEN);
        service.get(new DashboardQuery(null, null, "2025", null));
        verify(retrieval, times(1)).metrics(any(), any(), any(), any(), any());

        RetrievalVersion next = activate(4L);
        when(retrieval.metrics(next, DEFAULT, null, null, null)).thenReturn(response("2026"));
        assertThat(periods(SCREEN)).containsExactly("2026");
    }

    @Test
    void 저장한_결과에서_요청한_기간만_돌려준다() {
        RetrievalVersion version = activate(3L);
        when(retrieval.metrics(version, DEFAULT, null, null, null))
                .thenReturn(response("2024", "2024Q4", "2025Q1", "2025Q4", "2025", "2026Q1"));

        assertThat(periods(new DashboardQuery(null, null, "2025", "2025"))).containsExactly("2025Q1", "2025Q4", "2025");
        assertThat(periods(new DashboardQuery(null, null, "2025Q4", null))).containsExactly("2025Q4", "2025", "2026Q1");
        assertThat(periods(new DashboardQuery(null, null, null, "2025Q1"))).containsExactly("2024", "2024Q4", "2025Q1");
        assertThat(periods(new DashboardQuery(null, null, null, null))).hasSize(6);
    }

    @Test
    void 실패는_저장하지_않고_다음_요청이_다시_시도한다() {
        RetrievalVersion version = activate(3L);
        when(retrieval.metrics(version, DEFAULT, null, null, null))
                .thenThrow(new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE)).thenReturn(response("2025"));

        assertThatThrownBy(() -> service.get(SCREEN)).extracting("errorCode").isEqualTo(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
        assertThat(periods(SCREEN)).containsExactly("2025");
    }

    @Test
    void 동시에_온_첫_요청들은_한_번의_조회를_함께_기다린다() throws Exception {
        RetrievalVersion version = activate(3L);
        CountDownLatch release = new CountDownLatch(1);
        when(retrieval.metrics(version, DEFAULT, null, null, null)).thenAnswer(call -> {
            release.await();
            return response("2025");
        });
        List<CompletableFuture<DashboardResponse>> calls = Stream.generate(() -> CompletableFuture.supplyAsync(
                () -> service.get(SCREEN), task -> Thread.ofVirtual().start(task))).limit(5).toList();
        Thread.sleep(200);
        release.countDown();

        assertThat(calls).allSatisfy(c -> assertThat(c.get().values()).hasSize(1));
        verify(retrieval, times(1)).metrics(any(), any(), any(), any(), any());
    }

    @Test
    void 미리_부르기는_판마다_한_번이고_실패하면_다시_한다() {
        RetrievalVersion version = activate(3L);
        when(retrieval.metrics(version, DEFAULT, null, null, null)).thenReturn(response("2025"));
        FilingService filings = mock(FilingService.class);
        when(filings.search(any())).thenThrow(new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE)).thenReturn(List.of());
        DashboardWarmer warmer = new DashboardWarmer(dataSync, service, filings, TestCompanies.seed());

        for (int i = 0; i < 4; i++) {
            warmer.warm();
        }
        verify(filings, times(2)).search(any());
        verify(retrieval, times(1)).metrics(any(), any(), any(), any(), any());
        // 준비를 마친 판에서 둘러보기 기본 차트를 한 번씩 받는다(#754)
        verify(retrieval, times(DashboardWarmer.browseCharts(List.of("SKT", "KT", "LGU+")).size())).chart(eq(version), isNull(), any());

        when(dataSync.activeVersion()).thenReturn(Optional.empty());
        warmer.warm();
        verify(filings, times(2)).search(any());
    }

    @Test
    void 둘러보기_기본_차트는_세_회사의_연간_분기이고_연간_전용은_연간만이다() {
        List<ChartRequest> charts = DashboardWarmer.browseCharts(TestCompanies.seed().listedShortNames());
        assertThat(charts).hasSize(42).doesNotHaveDuplicates()
                .allSatisfy(r -> {
                    assertThat(r.analysisId()).isNull();
                    assertThat(r.basis()).isEqualTo("consolidated");
                    assertThat(r.unit()).isEqualTo("eok");
                    if (DashboardWarmer.ANNUAL_ONLY.contains(r.kind())) {
                        assertThat(r.period()).isEqualTo("y");
                    }
                });
        assertThat(charts).extracting(ChartRequest::company).containsOnly("SKT", "KT", "LGU+");
    }

    private RetrievalVersion activate(Long id) {
        DataVersion version = mock(DataVersion.class);
        when(version.getId()).thenReturn(id);
        when(version.getFilePath()).thenReturn("duckdb/" + id + ".duckdb");
        when(dataSync.activeVersion()).thenReturn(Optional.of(version));
        return new RetrievalVersion(id, "duckdb/" + id + ".duckdb");
    }

    private List<String> periods(DashboardQuery query) {
        DashboardResponse response = service.get(query);
        assertThat(response.missing()).extracting(DashboardResponse.Missing::period)
                .containsExactlyElementsOf(response.values().stream().map(DashboardResponse.Value::period).toList());
        return response.values().stream().map(DashboardResponse.Value::period).toList();
    }

    /** 기간마다 값 하나와 누락 하나가 있는 응답. */
    private static DashboardResponse response(String... periods) {
        return new DashboardResponse(
                Stream.of(periods).map(p -> new DashboardResponse.Value("rev", "SKT", "consolidated", p, BigDecimal.ONE,
                        "원", "c", null, null, null)).toList(),
                Stream.of(periods).map(p -> new DashboardResponse.Missing("dps", "SKT", "consolidated", p, "not_in_xbrl")).toList(),
                null);
    }

    @Test
    void 둘러보기_차트는_판과_요청_값마다_한_번만_받고_실패는_저장하지_않으며_새_판이면_다시_받는다() {
        ChartRequest request = new ChartRequest("kpis", "SKT", null, null, null);
        RetrievalVersion old = activate(3L);
        when(retrieval.chart(old, null, request)).thenThrow(new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE));
        assertThatThrownBy(() -> service.chart(USER, request)).extracting("errorCode")
                .isEqualTo(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
        reset(retrieval);
        ChartSpecResponse spec = mock(ChartSpecResponse.class);
        when(retrieval.chart(old, null, request)).thenReturn(spec);
        assertThat(service.chart(USER, request)).isSameAs(spec);                                  // 실패 뒤 다시 받는다
        assertThat(service.chart(7L, new ChartRequest("kpis", "SKT", "y", "consolidated", "eok"))).isSameAs(spec);  // 같은 값이면 저장한 것
        verify(retrieval, times(1)).chart(old, null, request);

        ChartRequest other = new ChartRequest("kpis", "KT", null, null, null);
        service.chart(USER, other);
        verify(retrieval, times(1)).chart(old, null, other);                                      // 다른 값은 따로 받는다

        RetrievalVersion next = activate(4L);
        service.chart(USER, request);
        verify(retrieval).chart(next, null, request);                                             // 새 판이면 다시 받는다
        verify(retrieval, never()).metrics(any(), any(), any(), any(), any());
        verifyNoInteractions(analyses);
    }

    @Test
    void 차트_회사는_회사_표의_상장사만_받고_목록_밖은_조회_전에_C001() {
        activate(3L);
        for (String bad : List.of("SKB", "삼성전자", "skt")) {    // 비상장, 표에 없음, 대소문자 다름(예전 @Pattern과 같음)
            assertThatThrownBy(() -> service.chart(USER, new ChartRequest("kpis", bad, null, null, null)))
                    .extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT);
            assertThatThrownBy(() -> service.chart(USER, new ChartRequest("kpis", bad, null, null, null, 42L)))
                    .extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT);
        }
        verifyNoInteractions(retrieval, analyses);                // 분석 권한 확인보다 먼저 거절한다(예전 요청 검증 순서)
        service.chart(USER, new ChartRequest("peer_opm", null, null, null, null));   // 회사 없는 동종사 순위는 그대로
    }

    @Test
    void 회사_표에_추가한_상장사는_차트를_받고_꺼진_상장사는_분석_차트에서만_받는다() {
        var samsung = new com.telescope.research.company.service.CompanyInfo("00126380", "삼성전자", "삼성전자", "005930",
                List.of(), true);
        var offKt = new com.telescope.research.company.service.CompanyInfo("00190321", "KT", "KT", "030200", List.of(), false);
        DashboardService wide = new DashboardService(dataSync, retrieval, analyses,
                com.telescope.research.company.service.CompanyCatalog.of(List.of(TestCompanies.SEED.get(0), offKt, samsung)));
        RetrievalVersion version = activate(3L);
        ChartRequest added = new ChartRequest("kpis", "삼성전자", null, null, null);
        wide.chart(USER, added);
        verify(retrieval).chart(version, null, added);

        assertThatThrownBy(() -> wide.chart(USER, new ChartRequest("kpis", "KT", null, null, null)))
                .extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT);   // 둘러보기(활성 판)는 켜진 회사만
        when(analyses.chartScope(USER, 42L)).thenReturn(new AnalysisChartScope(3L, AS_OF));
        stored(3L);
        ChartRequest old = new ChartRequest("kpis", "KT", null, null, null, 42L);
        wide.chart(USER, old);                                                   // 지난 판 분석 차트는 꺼진 회사도
        verify(retrieval).chart(any(), eq(AS_OF), eq(old));
    }

    @Test
    void 동시에_온_같은_둘러보기_차트_요청은_한_번의_조회를_함께_기다린다() throws Exception {
        ChartRequest request = new ChartRequest("perf_combo", "SKT", "q", null, null);
        RetrievalVersion version = activate(3L);
        CountDownLatch entered = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        ChartSpecResponse spec = mock(ChartSpecResponse.class);
        when(retrieval.chart(version, null, request)).thenAnswer(inv -> {
            entered.countDown();
            release.await(5, TimeUnit.SECONDS);
            return spec;
        });
        ExecutorService pool = Executors.newFixedThreadPool(2);
        try {
            Future<ChartSpecResponse> first = pool.submit(() -> service.chart(USER, request));
            assertThat(entered.await(5, TimeUnit.SECONDS)).isTrue();
            Future<ChartSpecResponse> second = pool.submit(() -> service.chart(USER, request));
            release.countDown();
            assertThat(first.get(5, TimeUnit.SECONDS)).isSameAs(spec);
            assertThat(second.get(5, TimeUnit.SECONDS)).isSameAs(spec);
        } finally {
            pool.shutdownNow();
        }
        verify(retrieval, times(1)).chart(version, null, request);
    }

    @Test
    void 분석_번호가_있으면_활성판이_아니라_분석_당시_판과_기준_시점으로_부른다() {
        activate(9L);
        ChartRequest request = new ChartRequest("perf_combo", "SKT", null, null, null, 42L);
        when(analyses.chartScope(USER, 42L)).thenReturn(new AnalysisChartScope(3L, AS_OF));
        stored(3L);

        service.chart(USER, request);

        verify(retrieval).chart(new RetrievalVersion(3L, "duckdb/3.duckdb"), AS_OF, request);
        verify(dataSync, never()).activeVersion();
    }

    @Test
    void 분석에_판이_없거나_판_기록이_없으면_F003이고_다른_판으로_그리지_않는다() {
        activate(9L);
        ChartRequest request = new ChartRequest("kpis", "SKT", null, null, null, 42L);
        when(analyses.chartScope(USER, 42L)).thenReturn(new AnalysisChartScope(null, AS_OF));
        assertThatThrownBy(() -> service.chart(USER, request)).extracting("errorCode")
                .isEqualTo(ErrorCode.ANALYSIS_FINANCIAL_DATA_GONE);

        when(analyses.chartScope(USER, 42L)).thenReturn(new AnalysisChartScope(3L, AS_OF));
        when(dataSync.version(3L)).thenReturn(Optional.empty());
        assertThatThrownBy(() -> service.chart(USER, request)).extracting("errorCode")
                .isEqualTo(ErrorCode.ANALYSIS_FINANCIAL_DATA_GONE);

        verifyNoInteractions(retrieval);
        verify(dataSync, never()).activeVersion();
    }

    @Test
    void 분석_당시_판_파일이_지워졌으면_F003이고_일시_장애는_F002다() {
        ChartRequest request = new ChartRequest("kpis", "SKT", null, null, null, 42L);
        when(analyses.chartScope(USER, 42L)).thenReturn(new AnalysisChartScope(3L, AS_OF));
        RetrievalVersion version = stored(3L);

        when(retrieval.chart(version, AS_OF, request)).thenThrow(new RetrievalVersionNotFoundException());
        assertThatThrownBy(() -> service.chart(USER, request)).extracting("errorCode")
                .isEqualTo(ErrorCode.ANALYSIS_FINANCIAL_DATA_GONE);

        reset(retrieval);
        when(retrieval.chart(version, AS_OF, request)).thenThrow(new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE));
        assertThatThrownBy(() -> service.chart(USER, request)).extracting("errorCode")
                .isEqualTo(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
        verify(retrieval, times(1)).chart(any(), any(), any());
    }

    @Test
    void 분석이_없거나_볼_권한이_없으면_그_오류를_그대로_전하고_조회하지_않는다() {
        ChartRequest request = new ChartRequest("kpis", "SKT", null, null, null, 42L);
        when(analyses.chartScope(USER, 42L)).thenThrow(new BusinessException(ErrorCode.CANVAS_ACCESS_DENIED));
        assertThatThrownBy(() -> service.chart(USER, request)).extracting("errorCode")
                .isEqualTo(ErrorCode.CANVAS_ACCESS_DENIED);
        verifyNoInteractions(retrieval, dataSync);
    }

    /** 판 번호로 찾을 수 있는 판 기록(활성 여부와 상관없음). */
    private RetrievalVersion stored(Long id) {
        DataVersion version = mock(DataVersion.class);
        when(version.getId()).thenReturn(id);
        when(version.getFilePath()).thenReturn("duckdb/" + id + ".duckdb");
        when(dataSync.version(id)).thenReturn(Optional.of(version));
        return new RetrievalVersion(id, "duckdb/" + id + ".duckdb");
    }
}
