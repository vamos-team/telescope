package com.telescope.research.infra.retrieval;

import com.telescope.common.auth.InternalApiKeyFilter;
import com.telescope.common.web.RequestIdInterceptor;
import io.micrometer.observation.ObservationRegistry;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.util.StringUtils;
import org.springframework.web.client.RestClient;

import java.net.URI;
import java.net.http.HttpClient;

@Configuration
@EnableConfigurationProperties(RetrievalClientProperties.class)
public class RetrievalClientConfig {
    @Bean
    RetrievalClient retrievalClient(RetrievalClientProperties properties, ObservationRegistry observations) {
        return "http".equals(properties.mode())
                ? new HttpRetrievalClient(builder(properties).observationRegistry(observations).build(), properties.maxConcurrent(), properties.maxWait()) : new RetrievalClientStub();
    }

    static RestClient.Builder builder(RetrievalClientProperties properties) {
        if (!StringUtils.hasText(properties.baseUrl()) || !StringUtils.hasText(properties.apiKey())) {
            throw new IllegalStateException("retrieval http 모드에는 주소와 내부 인증 키가 필요합니다.");
        }
        URI uri = URI.create(properties.baseUrl());
        if (!("http".equals(uri.getScheme()) || "https".equals(uri.getScheme())) || uri.getHost() == null
                || uri.getUserInfo() != null || uri.getQuery() != null || uri.getFragment() != null) {
            throw new IllegalStateException("retrieval 주소 형식이 올바르지 않습니다.");
        }
        HttpClient http = HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(properties.connectTimeout()).build();
        JdkClientHttpRequestFactory factory = new JdkClientHttpRequestFactory(http);
        factory.setReadTimeout(properties.readTimeout());
        return RestClient.builder().baseUrl(properties.baseUrl()).requestFactory(factory)
                .defaultHeader(InternalApiKeyFilter.HEADER, properties.apiKey())
                .requestInterceptor(new RequestIdInterceptor());
    }
}
