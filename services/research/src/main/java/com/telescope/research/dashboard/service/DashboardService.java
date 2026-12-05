package com.telescope.research.dashboard.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.dashboard.dto.ChartRequest;
import com.telescope.research.dashboard.dto.ChartSpecResponse;
import com.telescope.research.dashboard.dto.DashboardQuery;
import com.telescope.research.dashboard.dto.DashboardResponse;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.infra.retrieval.RetrievalClient;
import com.telescope.research.infra.retrieval.RetrievalVersion;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CompletionException;
import java.util.concurrent.atomic.AtomicReference;

/**
 * 대시보드 지표 조회.
 *
 * <p>데이터 판의 숫자는 바뀌지 않으므로, 화면이 쓰는 기본 조회(회사·지표를 고르지 않음)는 판마다 한 번만 retrieval에서 받아
 * 저장한다(#396). 전체 기간을 저장하고 기간은 여기서 거른다. 회사나 지표를 고른 조회는 저장하지 않는다.
 */
@Service
@RequiredArgsConstructor
public class DashboardService {
    private final DataSyncService dataSync;
    private final RetrievalClient retrieval;
    /** 가장 최근 판의 결과. 아직 받는 중일 수도 있다. */
    private final AtomicReference<Stored> stored = new AtomicReference<>();

    /** 활성 판의 지표를 돌려준다. 활성 판이 없거나 조회하지 못하면 {@code F002}. */
    public DashboardResponse get(DashboardQuery query) {
        query.validateRange();
        List<String> companies = query.companyList();
        List<String> metrics = query.metricList();
        RetrievalVersion version = activeVersion();
        if (query.companies() == null && query.metrics() == null) {
            return inRange(allOf(version, companies), query);
        }
        return retrieval.metrics(version, companies, metrics, query.from(), query.to());
    }

    /** 활성 판의 회사 재무 차트(ChartSpec v1). 계산은 retrieval이 하고 여기서는 판만 붙인다. */
    public ChartSpecResponse chart(ChartRequest request) {
        return retrieval.chart(activeVersion(), request);
    }

    private RetrievalVersion activeVersion() {
        return dataSync.activeVersion().map(v -> new RetrievalVersion(v.getId(), v.getFilePath()))
                .orElseThrow(() -> new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE));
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

    /** 요청한 기간의 값만 남긴다. */
    private static DashboardResponse inRange(DashboardResponse all, DashboardQuery query) {
        return new DashboardResponse(
                all.values().stream().filter(v -> query.contains(v.period())).toList(),
                all.missing().stream().filter(m -> query.contains(m.period())).toList(),
                all.dataset());
    }

    private record Stored(Long versionId, CompletableFuture<DashboardResponse> response) {
    }
}
