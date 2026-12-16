package com.telescope.research.infra.auth;

import com.telescope.common.auth.InternalApiKeyFilter;
import io.micrometer.observation.ObservationRegistry;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.web.client.RestClient;

import java.net.http.HttpClient;
import java.time.Duration;

/** auth 내부 API를 부르는 {@link PasswordChecker}를 등록한다(#986). 주소·내부 키는 회원 상태 검사(#516)와 같은 설정을 쓴다. */
@Configuration
public class PasswordCheckerConfig {

    private static final Duration CONNECT_TIMEOUT = Duration.ofSeconds(2);
    // BCrypt 비교가 들어가 회원 상태 조회보다 조금 넉넉히 둔다
    private static final Duration READ_TIMEOUT = Duration.ofSeconds(5);

    @Bean
    PasswordChecker passwordChecker(@Value("${app.auth-service.base-url:}") String baseUrl,
                                    @Value("${app.internal-api-key:}") String apiKey,
                                    ObjectProvider<ObservationRegistry> observations) {
        HttpClient httpClient = HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(CONNECT_TIMEOUT)
                .build();
        JdkClientHttpRequestFactory requestFactory = new JdkClientHttpRequestFactory(httpClient);
        requestFactory.setReadTimeout(READ_TIMEOUT);
        return new HttpPasswordChecker(RestClient.builder()
                .baseUrl(baseUrl)
                .defaultHeader(InternalApiKeyFilter.HEADER, apiKey)
                .requestFactory(requestFactory)
                .observationRegistry(observations.getIfAvailable(() -> ObservationRegistry.NOOP))
                .build());
    }
}
