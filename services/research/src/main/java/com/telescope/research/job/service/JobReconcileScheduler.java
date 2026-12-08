package com.telescope.research.job.service;

import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.time.Duration;

/**
 * 아무도 조회하지 않는 작업을 주기적으로 갱신한다(#590, {@code docs/backend/job.md} D12). 일은 {@link JobService#reconcileUnfinished}가 한다.
 *
 * <ul>
 *   <li>주기: {@code app.job.reconcile.interval}(기본 1분). 끝나지 않은 작업이 없으면 DB 조회 한 번으로 끝난다</li>
 *   <li>한 번에 확인하는 수: {@code app.job.reconcile.batch-size}(기본 50). 주기마다 지난번 다음 작업부터 순환한다</li>
 *   <li>ai에 연속으로 닿지 못한 작업을 끝내는 시간: {@code app.job.reconcile.stale-after}(기본 1시간)</li>
 * </ul>
 * 배치 전용 스케줄러({@code SchedulingConfig})에서 돈다. 예외는 여기서 로그로만 남긴다. 스케줄러 스레드로 올리면 그 회차가 조용히 사라진다.
 * {@code app.job.reconcile.enabled=false}면 등록하지 않는다(테스트·로컬에서 끌 때).
 */
@Slf4j
@Component
@ConditionalOnProperty(name = "app.job.reconcile.enabled", havingValue = "true", matchIfMissing = true)
public class JobReconcileScheduler {

    private final JobService jobService;
    private final int batchSize;
    private final Duration staleAfter;

    /**
     * @param batchSize  한 주기에 확인하는 작업 수(1 이상)
     * @param staleAfter ai에 연속으로 닿지 못한 작업을 끝내기까지 기다리는 시간(0보다 큼)
     */
    public JobReconcileScheduler(JobService jobService,
                                 @Value("${app.job.reconcile.batch-size:50}") int batchSize,
                                 @Value("${app.job.reconcile.stale-after:PT1H}") Duration staleAfter) {
        if (batchSize < 1) {
            throw new IllegalArgumentException("app.job.reconcile.batch-size는 1 이상이어야 합니다: " + batchSize);
        }
        if (staleAfter.isNegative() || staleAfter.isZero()) {
            throw new IllegalArgumentException("app.job.reconcile.stale-after는 0보다 커야 합니다: " + staleAfter);
        }
        this.jobService = jobService;
        this.batchSize = batchSize;
        this.staleAfter = staleAfter;
    }

    /** 끝나지 않은 작업을 한 번 갱신한다. 확인하거나 끝낸 것이 있을 때만 로그를 남긴다. */
    @Scheduled(fixedDelayString = "${app.job.reconcile.interval:PT1M}", initialDelayString = "${app.job.reconcile.interval:PT1M}")
    public void reconcileScheduled() {
        try {
            JobService.ReconcileResult result = jobService.reconcileUnfinished(batchSize, staleAfter);
            if (result.checked() > 0) {
                log.info("작업 주기 갱신: checked={}, expired={}", result.checked(), result.expired());
            }
        } catch (RuntimeException e) {
            log.error("작업 주기 갱신 실패", e);
        }
    }
}
