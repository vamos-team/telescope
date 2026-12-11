package com.telescope.research.datasync.service;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.ConstructorBinding;
import org.springframework.boot.context.properties.bind.DefaultValue;

import java.time.Duration;

/**
 * 재무 데이터 적재 설정({@code app.datasync}).
 *
 * <p>대상 회사(DART 고유번호·이름·별칭)는 설정이 아니라 회사 표에서 읽는다({@code CompanyCatalog}, #899).
 * 예전 {@code corp-codes}·{@code company-names}·{@code company-aliases}는 지웠다. 값이 남아 있어도 읽지 않는다.
 *
 * @param years      공시 접수 기간. 오늘부터 몇 년 전까지 받을지
 * @param staleAfter ai에 연속으로 이만큼 닿지 못한 적재를 끝낸다(#874)
 */
@ConfigurationProperties(prefix = "app.datasync")
public record DataSyncProperties(
        @DefaultValue("5") int years,
        Duration staleAfter
) {

    /** ai에 연속으로 닿지 못한 적재를 끝내는 기본 시간(#874). 주기 갱신의 기본값({@code app.job.reconcile.stale-after})과 같다. */
    public static final Duration DEFAULT_STALE_AFTER = Duration.ofHours(1);

    /**
     * {@code years}가 1보다 작으면 기동하지 않는다. {@code staleAfter}가 없으면 {@link #DEFAULT_STALE_AFTER}, 0 이하면 기동하지 않는다.
     */
    @ConstructorBinding
    public DataSyncProperties {
        staleAfter = staleAfter == null ? DEFAULT_STALE_AFTER : staleAfter;
        if (staleAfter.isZero() || staleAfter.isNegative()) {
            throw new IllegalStateException("app.datasync.stale-after는 0보다 커야 합니다.");
        }
        if (years < 1) {
            throw new IllegalStateException("app.datasync.years는 1 이상이어야 합니다.");
        }
    }

    /** 만료 시간을 기본값으로 둔다. 만료와 상관없는 곳(테스트 등)이 만들 때 쓴다. */
    public DataSyncProperties(int years) {
        this(years, null);
    }
}
