package com.telescope.research.dashboard.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.company.service.CompanyCatalog;
import com.telescope.research.analysis.dto.AnalysisChartScope;
import com.telescope.research.analysis.service.AnalysisService;
import com.telescope.research.dashboard.dto.ChartRequest;
import com.telescope.research.dashboard.dto.ChartSpecResponse;
import com.telescope.research.dashboard.dto.DashboardQuery;
import com.telescope.research.dashboard.dto.DashboardResponse;
import com.telescope.research.dashboard.dto.FinancialMetricsQuery;
import com.telescope.research.dashboard.dto.MetricKeyResponse;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.infra.retrieval.RetrievalClient;
import com.telescope.research.infra.retrieval.RetrievalVersion;
import com.telescope.research.infra.retrieval.RetrievalVersionNotFoundException;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CompletionException;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentMap;
import java.util.concurrent.atomic.AtomicReference;

/**
 * 대시보드 지표 조회.
 *
 * <p>데이터 판의 숫자는 바뀌지 않으므로, 화면이 쓰는 기본 조회(회사·지표를 고르지 않음)는 판마다 한 번만 retrieval에서 받아
 * 저장한다(#396). 전체 기간을 저장하고 기간은 여기서 거른다. 회사나 지표를 고른 조회는 저장하지 않는다.
 *
 * <p>둘러보기 차트(분석 번호 없음)도 판과 요청 값으로 저장한다(#754). 분석 차트는 판·기준 시점이 분석마다 달라 저장하지 않는다.
 */
@Service
@RequiredArgsConstructor
public class DashboardService {
    private final DataSyncService dataSync;
    private final RetrievalClient retrieval;
    private final AnalysisService analyses;
    /** 회사를 고르지 않았을 때의 기본 회사(켜진 상장사, 회사 표 #899). */
    private final CompanyCatalog companyCatalog;
    /** 가장 최근 판의 결과. 아직 받는 중일 수도 있다. */
    private final AtomicReference<Stored> stored = new AtomicReference<>();
    /** 가장 최근 판의 둘러보기 차트(요청 값 → 결과, #754). 판이 바뀌면 통째로 바꿔 예전 판 것은 버린다. */
    private final AtomicReference<StoredCharts> charts = new AtomicReference<>();

    /** 활성 판의 지표를 돌려준다. 활성 판이 없거나 조회하지 못하면 {@code F002}. */
    public DashboardResponse get(DashboardQuery query) {
        query.validateRange();
        List<String> companies = query.companyList(companyCatalog.listedShortNames());
        List<String> metrics = query.metricList();
        RetrievalVersion version = activeVersion();
        if (query.companies() == null && query.metrics() == null) {
            return inRange(allOf(version, companies), query);
        }
        return retrieval.metrics(version, companies, metrics, query.from(), query.to());
    }

    /**
     * 고른 회사·계정·기간의 수치(#540, 공개 조회). 대시보드와 같은 retrieval 지표 조회를 쓰고, 활성 판은 서버가 정한다.
     *
     * @throws BusinessException 기간·형식이 틀리면 {@code C001}, 활성 판이 없거나 조회하지 못하면 {@code F002}
     */
    public DashboardResponse metrics(FinancialMetricsQuery query) {
        return get(query.toDashboardQuery());
    }

    /**
     * 쓸 수 있는 계정 키 목록(#540). 키 사전은 retrieval에만 있어 그대로 전달한다(판과 상관없다).
     *
     * @throws BusinessException retrieval에서 받지 못하면 {@code F002}, 내부 인증 실패는 {@code C999}
     */
    public List<MetricKeyResponse> metricKeys() {
        return retrieval.metricKeys();
    }

    /**
     * 회사 재무 차트(ChartSpec v1). 계산은 retrieval이 하고 여기서는 판(과 기준 시점)만 붙인다.
     *
     * <p>분석 번호가 없으면 활성 판으로, 기준 시점 없이 그린다(둘러보기). 있으면 그 분석을 시작할 때 고정한 판과 기준 시점으로
     * 그려, 검토 근거를 열었을 때 검토가 본 값과 같은 값을 보여 준다(#482). 이때 다른 판이나 최신 값으로 대신 그리지 않는다.
     *
     * <p>회사는 회사 표의 상장사만 받는다(#922). 둘러보기는 활성 판이라 켜진 상장사, 분석 차트는 지난 판이라 꺼진 상장사도
     * 받는다. 회사 표에는 있지만 그 판에 아직 없는 회사는 retrieval이 거절해 {@code F002}가 된다.
     *
     * @throws BusinessException 목록 밖 회사면 {@code C001}, 분석이 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}, 분석에 판이 없거나 그 판 파일이
     *                           지워졌으면 {@code F003}, 활성 판이 없거나 조회하지 못하면 {@code F002}
     */
    public ChartSpecResponse chart(Long userId, ChartRequest request) {
        requireListed(request);
        if (request.analysisId() == null) {
            return browseChart(activeVersion(), request);
        }
        AnalysisChartScope scope = analyses.chartScope(userId, request.analysisId());
        RetrievalVersion version = dataSync.version(scope.dataVersionId()).map(DashboardService::toRetrieval)
                .orElseThrow(() -> new BusinessException(ErrorCode.ANALYSIS_FINANCIAL_DATA_GONE));
        try {
            return retrieval.chart(version, scope.asOfDate(), request);
        } catch (RetrievalVersionNotFoundException e) {
            throw new BusinessException(ErrorCode.ANALYSIS_FINANCIAL_DATA_GONE);
        }
    }

    /**
     * 차트 회사가 회사 표의 상장사인지 본다. 예전 요청 검증({@code @Pattern})처럼 다른 조회보다 먼저 {@code C001}로 거절한다.
     * 회사가 없는 요청(동종사 순위)은 요청 검증이 이미 걸렀다.
     */
    private void requireListed(ChartRequest request) {
        if (request.company() == null) {
            return;
        }
        List<String> allowed = request.analysisId() == null
                ? companyCatalog.listedShortNames() : companyCatalog.allListedShortNames();
        if (!allowed.contains(request.company())) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "company: 차트를 그릴 수 있는 회사가 아닙니다.");
        }
    }

    private RetrievalVersion activeVersion() {
        return dataSync.activeVersion().map(DashboardService::toRetrieval)
                .orElseThrow(() -> new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE));
    }

    /** 판 기록을 retrieval에 넘길 판으로 바꾼다. 파일 위치는 화면 입력이 아니라 DB에서만 온다. */
    private static RetrievalVersion toRetrieval(DataVersion version) {
        return new RetrievalVersion(version.getId(), version.getFilePath());
    }

    /**
     * 판의 전체 기간 결과. 처음이면 retrieval에서 받고, 같은 때 온 다른 요청은 그 결과를 함께 기다린다.
     * 실패는 저장하지 않아 다음 요청이 다시 시도한다.
     */
    private DashboardResponse allOf(RetrievalVersion version, List<String> companies) {
        Stored mine = new Stored(version.id(), new CompletableFuture<>());
        Stored current = stored.updateAndGet(s -> s != null && s.versionId().equals(version.id()) ? s : mine);
        if (current == mine) {
            try {
                mine.response().complete(retrieval.metrics(version, companies, null, null, null));
            } catch (Throwable e) {
                stored.compareAndSet(mine, null);
                mine.response().completeExceptionally(e);
            }
        }
        try {
            return current.response().join();
        } catch (CompletionException e) {
            throw e.getCause() instanceof RuntimeException cause ? cause : e;
        }
    }

    /**
     * 둘러보기 차트(#754). 판과 요청 값으로 저장하고, 같은 때 온 같은 요청은 한 번의 조회를 함께 기다린다.
     * 실패는 저장하지 않아 다음 요청이 다시 시도한다. 판이 바뀌면 새 저장소로 바꾼다.
     */
    private ChartSpecResponse browseChart(RetrievalVersion version, ChartRequest request) {
        StoredCharts store = charts.updateAndGet(
                s -> s != null && s.versionId().equals(version.id()) ? s : new StoredCharts(version.id(), new ConcurrentHashMap<>()));
        CompletableFuture<ChartSpecResponse> mine = new CompletableFuture<>();
        CompletableFuture<ChartSpecResponse> current = store.byRequest().putIfAbsent(request, mine);
        if (current == null) {
            current = mine;
            try {
                mine.complete(retrieval.chart(version, null, request));
            } catch (Throwable e) {
                store.byRequest().remove(request, mine);
                mine.completeExceptionally(e);
            }
        }
        try {
            return current.join();
        } catch (CompletionException e) {
            throw e.getCause() instanceof RuntimeException cause ? cause : e;
        }
    }

    /** 요청한 기간의 값만 남긴다. */
    private static DashboardResponse inRange(DashboardResponse all, DashboardQuery query) {
        return new DashboardResponse(
                all.values().stream().filter(v -> query.contains(v.period())).toList(),
                all.missing().stream().filter(m -> query.contains(m.period())).toList(),
                all.dataset());
    }

    private record Stored(Long versionId, CompletableFuture<DashboardResponse> response) {
    }

    /** 한 판의 둘러보기 차트. 요청 값({@link ChartRequest}는 레코드라 값으로 같음을 본다) → 결과. */
    private record StoredCharts(Long versionId, ConcurrentMap<ChartRequest, CompletableFuture<ChartSpecResponse>> byRequest) {
    }
}
