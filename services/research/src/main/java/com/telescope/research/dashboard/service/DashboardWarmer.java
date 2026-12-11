package com.telescope.research.dashboard.service;

import com.telescope.research.company.service.CompanyCatalog;
import com.telescope.research.dashboard.dto.ChartRequest;
import com.telescope.research.dashboard.dto.DashboardQuery;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.filing.service.FilingService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;

/**
 * 서버가 시작하거나 새 데이터 판이 켜지면 대시보드와 공시 검색을 미리 한 번 불러, 사용자가 첫 계산을 기다리지 않게 한다(#396).
 * 이어서 둘러보기 기본 차트({@link #BROWSE_CHARTS})도 미리 받아 {@link DashboardService}의 차트 저장을 채운다(#754).
 * 판이 바뀌었는지는 주기적으로 확인한다. retrieval 연결이 꺼진 환경에서는 돌지 않는다.
 */
@Slf4j
@Component
@RequiredArgsConstructor
@ConditionalOnProperty(prefix = "infra.retrieval-client", name = "mode", havingValue = "http")
public class DashboardWarmer {

    /** 둘러보기 차트 프리셋(ChartRequest·화면 SPEC_KINDS와 같음). */
    static final List<String> BROWSE_KINDS = List.of("kpis", "perf_combo", "margin_lines", "growth_rev_op", "stab_ratios",
            "bs_le", "cf_act", "capex_combo", "peer_opm", "yoy_heat");
    /** 분기를 골라도 연간으로 받는 프리셋(화면 chartSpec.ts ANNUAL_ONLY와 같음). */
    static final Set<String> ANNUAL_ONLY = Set.of("kpis", "stab_ratios", "bs_le", "cf_act", "capex_combo", "peer_opm");

    private final DataSyncService dataSync;
    private final DashboardService dashboard;
    private final FilingService filings;
    /** 화면 둘러보기가 처음 여는 회사(켜진 상장사, 회사 표 #899). 동종사 순위(peer_opm)도 화면이 고른 회사를 실어 보내므로 회사마다 받는다. */
    private final CompanyCatalog companies;
    /** 마지막으로 준비를 마친 판. 스케줄러가 한 번에 하나씩만 부른다. */
    private Long warmedVersionId;

    /** 활성 판이 바뀌었으면 미리 부른다. 실패하면 다음 주기에 다시 한다. */
    @Scheduled(fixedDelayString = "${app.dashboard.warm-interval:PT30S}", initialDelayString = "PT5S")
    public void warm() {
        Long versionId = null;
        try {
            versionId = dataSync.activeVersion().map(DataVersion::getId).orElse(null);
            if (versionId == null || versionId.equals(warmedVersionId)) {
                return;
            }
            long start = System.nanoTime();
            // 검색 색인을 만드는 동안 대시보드도 기다리므로 대시보드를 먼저 받는다
            dashboard.get(new DashboardQuery(null, null, null, null));
            filings.search("매출");
            warmedVersionId = versionId;
            log.info("대시보드·공시 검색 준비 완료: dataVersionId={}, {}ms", versionId, (System.nanoTime() - start) / 1_000_000);
            warmCharts(versionId);
        } catch (RuntimeException e) {
            log.warn("대시보드·공시 검색 준비 실패, 다음 주기에 다시 한다: dataVersionId={}, reason={}", versionId, e.getMessage());
        }
    }

    /**
     * 둘러보기 기본 차트를 하나씩 받는다(#754). retrieval 조회 자리를 사용자 요청과 나눠 쓰도록 한 번에 하나씩 보낸다.
     * 받지 못한 차트는 건너뛴다. 사용자가 열 때 다시 받는다.
     */
    private void warmCharts(Long versionId) {
        long start = System.nanoTime();
        int failed = 0;
        List<ChartRequest> charts = browseCharts(companies.listedShortNames());
        for (ChartRequest request : charts) {
            try {
                dashboard.chart(null, request);
            } catch (RuntimeException e) {
                failed++;
            }
        }
        log.info("둘러보기 차트 준비 완료: dataVersionId={}, {}건 중 실패 {}건, {}ms", versionId, charts.size(), failed,
                (System.nanoTime() - start) / 1_000_000);
    }

    /** 둘러보기가 처음 열 때 보내는 차트 요청: 회사 × 연간·분기, 연결·억원(화면 기본값). 연간 전용은 연간 하나. */
    static List<ChartRequest> browseCharts(List<String> companies) {
        List<ChartRequest> out = new ArrayList<>();
        for (String company : companies) {
            for (String kind : BROWSE_KINDS) {
                out.add(new ChartRequest(kind, company, "y", "consolidated", "eok"));
                if (!ANNUAL_ONLY.contains(kind)) {
                    out.add(new ChartRequest(kind, company, "q", "consolidated", "eok"));
                }
            }
        }
        return List.copyOf(out);
    }
}
