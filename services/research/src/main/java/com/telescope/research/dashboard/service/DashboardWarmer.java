package com.telescope.research.dashboard.service;

import com.telescope.research.dashboard.dto.DashboardQuery;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.filing.service.FilingService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

/**
 * 서버가 시작하거나 새 데이터 판이 켜지면 대시보드와 공시 검색을 미리 한 번 불러, 사용자가 첫 계산을 기다리지 않게 한다(#396).
 * 판이 바뀌었는지는 주기적으로 확인한다. retrieval 연결이 꺼진 환경에서는 돌지 않는다.
 */
@Slf4j
@Component
@RequiredArgsConstructor
@ConditionalOnProperty(prefix = "infra.retrieval-client", name = "mode", havingValue = "http")
public class DashboardWarmer {

    private final DataSyncService dataSync;
    private final DashboardService dashboard;
    private final FilingService filings;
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
        } catch (RuntimeException e) {
            log.warn("대시보드·공시 검색 준비 실패, 다음 주기에 다시 한다: dataVersionId={}, reason={}", versionId, e.getMessage());
        }
    }
}
