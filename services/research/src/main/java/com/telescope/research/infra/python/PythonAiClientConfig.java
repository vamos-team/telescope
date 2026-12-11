package com.telescope.research.infra.python;

import com.telescope.research.company.service.CompanyCatalog;
import io.micrometer.observation.ObservationRegistry;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.boot.convert.DurationStyle;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.util.StringUtils;
import org.springframework.web.client.RestClient;

import java.net.http.HttpClient;
import java.time.Duration;
import java.util.Map;

/**
 * {@code infra.python-ai-client.mode=http}일 때 ai/server를 실제로 호출하는 {@link PythonAiClientHttp}를 등록한다.
 * 기본({@code stub})은 {@link PythonAiClientStub}이 등록된다.
 */
@Configuration
@EnableConfigurationProperties(PythonAiClientProperties.class)
public class PythonAiClientConfig {

    static final String API_KEY_HEADER = "X-Internal-Api-Key";

    /**
     * 실제 HTTP 구현을 만든다. 시작 호출과 상태 조회는 읽기 타임아웃만 달리한 클라이언트를 쓴다.
     *
     * @throws IllegalStateException 주소나 비밀키가 비어 있을 때. 잘못된 배포 설정을 기동 시점에 알린다
     */
    @Bean
    @ConditionalOnProperty(prefix = "infra.python-ai-client", name = "mode", havingValue = "http")
    PythonAiClient pythonAiClientHttp(PythonAiClientProperties properties, ObservationRegistry observations) {
        if (!StringUtils.hasText(properties.baseUrl())) {
            throw new IllegalStateException("infra.python-ai-client.mode=http이면 AI_SERVICE_BASE_URL이 필요합니다.");
        }
        if (!StringUtils.hasText(properties.ingestBaseUrl())) {
            throw new IllegalStateException("infra.python-ai-client.mode=http이면 INGEST_SERVICE_BASE_URL이 필요합니다.");
        }
        if (!StringUtils.hasText(properties.apiKey())) {
            throw new IllegalStateException("infra.python-ai-client.mode=http이면 AI_SERVICE_API_KEY가 필요합니다.");
        }
        return new PythonAiClientHttp(
                builder(properties.baseUrl(), properties, properties.startReadTimeout()).observationRegistry(observations).build(),
                builder(properties.baseUrl(), properties, properties.statusReadTimeout()).observationRegistry(observations).build(),
                builder(properties.ingestBaseUrl(), properties, properties.startReadTimeout()).observationRegistry(observations).build(),
                builder(properties.ingestBaseUrl(), properties, properties.statusReadTimeout()).observationRegistry(observations).build());
    }

    /**
     * 네이버 뉴스 실시간 검색·기사 고르기(#686) 실제 구현. ingestion-worker 동기 내부 경로를 부른다. 네이버 호출과 원문 페이지
     * 받기를 기다리므로 읽기 타임아웃을 따로 길게 둔다({@code infra.python-ai-client.news-read-timeout}, 기본 30초).
     */
    @Bean
    @ConditionalOnProperty(prefix = "infra.python-ai-client", name = "mode", havingValue = "http")
    NewsLiveClient newsLiveClientHttp(PythonAiClientProperties properties, ObservationRegistry observations,
                                      @Value("${infra.python-ai-client.news-read-timeout:30s}") String readTimeout,
                                      ObjectProvider<CompanyCatalog> companies) {
        if (!StringUtils.hasText(properties.ingestBaseUrl()) || !StringUtils.hasText(properties.apiKey())) {
            throw new IllegalStateException("infra.python-ai-client.mode=http이면 INGEST_SERVICE_BASE_URL과 AI_SERVICE_API_KEY가 필요합니다.");
        }
        // 회사 정보는 부를 때마다 회사 표에서 찾는다(꺼진 회사 포함, 고르기 확인은 서비스가 이미 했다, #913)
        return new NewsLiveClientHttp(builder(properties.ingestBaseUrl(), properties, DurationStyle.detectAndParse(readTimeout))
                .observationRegistry(observations).build(), corpCode -> {
                    CompanyCatalog catalog = companies.getIfAvailable();
                    return catalog == null ? java.util.Optional.empty()
                            : catalog.all().stream().filter(c -> c.corpCode().equals(corpCode)).findFirst();
                });
    }

    /** 가짜 구현(기본 {@code stub}). 네이버를 부르지 않는다. 카드의 회사 이름은 회사 표(#899)의 짧은 이름으로 채운다. */
    @Bean
    @ConditionalOnProperty(prefix = "infra.python-ai-client", name = "mode", havingValue = "stub", matchIfMissing = true)
    NewsLiveClient newsLiveClientStub(ObjectProvider<CompanyCatalog> companies) {
        return new NewsLiveClientStub(() -> {
            CompanyCatalog catalog = companies.getIfAvailable();
            return catalog == null ? Map.of() : catalog.namesByCorpCode();
        });
    }

    /** 주소·비밀키 헤더·타임아웃을 갖춘 클라이언트 빌더. 테스트도 같은 설정으로 만든다. */
    static RestClient.Builder builder(String baseUrl, PythonAiClientProperties properties, Duration readTimeout) {
        // HTTP/1.1로 고정한다. JDK 기본값(HTTP/2)은 http:// 주소에 h2c 업그레이드를 시도하는데,
        // ai/server(uvicorn)는 업그레이드 요청의 본문을 받지 못해 POST가 422(body 누락)로 거절됐다(로컬 확인).
        HttpClient httpClient = HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(properties.connectTimeout())
                .build();
        JdkClientHttpRequestFactory requestFactory = new JdkClientHttpRequestFactory(httpClient);
        requestFactory.setReadTimeout(readTimeout);
        return RestClient.builder()
                .baseUrl(baseUrl)
                .defaultHeader(API_KEY_HEADER, properties.apiKey())
                .requestFactory(requestFactory);
    }
}
