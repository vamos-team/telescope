package com.telescope.auth.user.service;

import org.springframework.boot.context.properties.ConfigurationProperties;

import java.time.Duration;

/**
 * 리프레시 토큰 설정(#541). 환경변수 {@code AUTH_REFRESH_TOKEN_EXPIRY}, {@code AUTH_REFRESH_TOKEN_REUSE_GRACE}로 바꿀 수 있다.
 *
 * @param expiry     유효 기간. 기본 14일
 * @param reuseGrace 이미 쓴 토큰을 다시 받아 주는 시간(#920). 기본 1분. 0이면 받아 주지 않는다
 */
@ConfigurationProperties(prefix = "app.auth.refresh-token")
public record RefreshTokenProperties(Duration expiry, Duration reuseGrace) {

    static final Duration DEFAULT_EXPIRY = Duration.ofDays(14);
    /** 화면이 재발급 응답을 기다리는 시간(15초)이 지나 다시 시도해도 들어올 만큼 */
    static final Duration DEFAULT_REUSE_GRACE = Duration.ofMinutes(1);

    public RefreshTokenProperties {
        if (expiry == null) expiry = DEFAULT_EXPIRY;
        if (expiry.isNegative() || expiry.isZero()) {
            throw new IllegalArgumentException("app.auth.refresh-token.expiry는 0보다 커야 합니다: " + expiry);
        }
        if (reuseGrace == null) reuseGrace = DEFAULT_REUSE_GRACE;
        if (reuseGrace.isNegative()) {
            throw new IllegalArgumentException("app.auth.refresh-token.reuse-grace는 0 이상이어야 합니다: " + reuseGrace);
        }
    }
}
