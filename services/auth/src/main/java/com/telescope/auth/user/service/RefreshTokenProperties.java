package com.telescope.auth.user.service;

import org.springframework.boot.context.properties.ConfigurationProperties;

import java.time.Duration;

/**
 * 리프레시 토큰 설정(#541). 환경변수 {@code AUTH_REFRESH_TOKEN_EXPIRY}로 바꿀 수 있다.
 *
 * @param expiry 유효 기간. 기본 14일
 */
@ConfigurationProperties(prefix = "app.auth.refresh-token")
public record RefreshTokenProperties(Duration expiry) {

    static final Duration DEFAULT_EXPIRY = Duration.ofDays(14);

    public RefreshTokenProperties {
        if (expiry == null) expiry = DEFAULT_EXPIRY;
        if (expiry.isNegative() || expiry.isZero()) {
            throw new IllegalArgumentException("app.auth.refresh-token.expiry는 0보다 커야 합니다: " + expiry);
        }
    }
}
