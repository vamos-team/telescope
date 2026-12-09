package com.telescope.common.auth;

import com.telescope.common.web.RequestIdInterceptor;
import io.micrometer.observation.ObservationRegistry;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.AutoConfiguration;
import org.springframework.boot.autoconfigure.condition.ConditionalOnMissingBean;
import org.springframework.context.annotation.Bean;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.util.StringUtils;
import org.springframework.web.client.RestClient;

import java.net.http.HttpClient;
import java.time.Clock;
import java.time.Duration;

/**
 * 인증 구현이 빈으로 없을 때 쓰는 안전한 기본 빈. 평소에는 JWT 구현({@link JwtTokenProvider},
 * {@link SecurityContextCurrentUserProvider})이 있어 빠진다. 자동 설정으로 등록해(`META-INF/spring/...AutoConfiguration.imports`)
 * 다른 구현이 빈으로 등록돼 있으면 확실히 빠지게 한다. 일반 설정 클래스의 {@code @ConditionalOnMissingBean}은
 * 평가 순서가 보장되지 않아 두 구현이 함께 등록될 수 있다.
 */
@Slf4j
@AutoConfiguration
public class AuthConfig {

    /** 회원 상태 조회 시간 제한. 요청마다 앞에 붙으므로 짧게 둔다(실패하면 마지막 결과를 쓴다). */
    private static final Duration CHECK_CONNECT_TIMEOUT = Duration.ofMillis(500);
    private static final Duration CHECK_READ_TIMEOUT = Duration.ofSeconds(1);

    /** 다른 {@link CurrentUserProvider}가 없을 때만 쓰는, 항상 401을 내는 기본 구현을 등록한다. */
    @Bean
    @ConditionalOnMissingBean(CurrentUserProvider.class)
    CurrentUserProvider unauthenticatedCurrentUserProvider() {
        return new UnauthenticatedCurrentUserProvider();
    }

    /**
     * 회원 상태 검사(#516). 다른 구현(auth의 DB 검사)이 없으면 auth 내부 API를 부르는 구현을 쓴다.
     * auth 주소({@code app.auth-service.base-url})가 없거나 {@code app.auth-service.account-check.enabled=false}면 검사하지 않는다.
     */
    @Bean
    @ConditionalOnMissingBean(AccountStatusGuard.class)
    AccountStatusGuard httpAccountStatusGuard(
            @Value("${app.auth-service.base-url:}") String baseUrl,
            @Value("${app.internal-api-key:}") String apiKey,
            @Value("${app.auth-service.account-check.enabled:true}") boolean enabled,
            @Value("${app.auth-service.account-check.cache-ttl:PT5S}") Duration ttl,
            Clock clock,
            ObjectProvider<ObservationRegistry> observations) {
        if (!enabled || !StringUtils.hasText(baseUrl)) {
            log.warn("회원 상태 검사를 하지 않습니다(auth 주소 없음 또는 꺼짐). 강퇴된 회원도 토큰 만료까지 쓸 수 있습니다");
            return AccountStatusGuard.NONE;
        }
        HttpClient httpClient = HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(CHECK_CONNECT_TIMEOUT)
                .build();
        JdkClientHttpRequestFactory requestFactory = new JdkClientHttpRequestFactory(httpClient);
        requestFactory.setReadTimeout(CHECK_READ_TIMEOUT);
        RestClient client = RestClient.builder()
                .baseUrl(baseUrl)
                .defaultHeader(InternalApiKeyFilter.HEADER, apiKey)
                .requestInterceptor(new RequestIdInterceptor())
                .requestFactory(requestFactory)
                .observationRegistry(observations.getIfAvailable(() -> ObservationRegistry.NOOP))
                .build();
        return new HttpAccountStatusGuard(client, ttl, clock);
    }

    /** 다른 {@link AccessTokenVerifier}가 없을 때만 쓰는, 모든 토큰을 거절하는 기본 구현을 등록한다. */
    @Bean
    @ConditionalOnMissingBean(AccessTokenVerifier.class)
    AccessTokenVerifier rejectingAccessTokenVerifier() {
        return new RejectingAccessTokenVerifier();
    }
}
