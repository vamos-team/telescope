package com.telescope.research.infra.canvas;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.telescope.common.auth.InternalApiKeyFilter;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.web.RequestIdInterceptor;
import io.micrometer.observation.ObservationRegistry;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientResponseException;

import java.net.http.HttpClient;
import java.time.Duration;
import java.util.Locale;

/**
 * canvas 서비스의 내부 API를 HTTP로 부른다.
 * 권한을 확인하지 못하면(응답 없음·오류) 막는다. 모르면 거절한다.
 */
@Slf4j
@Component
public class HttpCanvasClient implements CanvasClient {

    private static final Duration CONNECT_TIMEOUT = Duration.ofSeconds(1);
    private static final Duration READ_TIMEOUT = Duration.ofSeconds(2);

    private final RestClient client;

    @Autowired
    public HttpCanvasClient(@Value("${app.canvas-service.base-url}") String baseUrl,
                            @Value("${app.internal-api-key:}") String apiKey,
                            ObservationRegistry observations) {
        HttpClient httpClient = HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(CONNECT_TIMEOUT)
                .build();
        JdkClientHttpRequestFactory requestFactory = new JdkClientHttpRequestFactory(httpClient);
        requestFactory.setReadTimeout(READ_TIMEOUT);
        this.client = RestClient.builder()
                .baseUrl(baseUrl)
                .defaultHeader(InternalApiKeyFilter.HEADER, apiKey)
                .requestInterceptor(new RequestIdInterceptor())
                .requestFactory(requestFactory)
                .observationRegistry(observations)
                .build();
    }

    HttpCanvasClient(RestClient client) {
        this.client = client;
    }

    @Override
    public void requireView(Long canvasId, Long userId) {
        if (roleOf(canvasId, userId) == null) {
            throw new BusinessException(ErrorCode.CANVAS_ACCESS_DENIED);
        }
    }

    @Override
    public void requireEdit(Long canvasId, Long userId) {
        String role = roleOf(canvasId, userId);
        if (role == null) {
            throw new BusinessException(ErrorCode.CANVAS_ACCESS_DENIED);
        }
        if (!canEdit(role)) {
            throw new BusinessException(ErrorCode.CANVAS_EDIT_DENIED);
        }
    }

    @Override
    public CanvasSnapshotResponse snapshot(Long canvasId, Long userId) {
        SnapshotEnvelope body = get("/internal/v1/canvases/{id}/snapshot?userId={userId}", SnapshotEnvelope.class,
                canvasId, userId);
        if (body == null || body.data() == null) {
            throw failClosed(canvasId, new IllegalStateException("캔버스 상태 응답이 비어 있음"));
        }
        return body.data();
    }

    private String roleOf(Long canvasId, Long userId) {
        AccessEnvelope body = get("/internal/v1/canvases/{id}/access?userId={userId}", AccessEnvelope.class,
                canvasId, userId);
        Access access = body == null ? null : body.data();
        return access == null || !access.active() ? null : access.role();
    }

    /** canvas 내부 API를 부른다. canvas가 준 권한 없음·없는 캔버스는 그대로 전하고, 그 밖의 실패는 막는다. */
    private <T> T get(String uri, Class<T> type, Long canvasId, Long userId) {
        try {
            return client.get().uri(uri, canvasId, userId).retrieve().body(type);
        } catch (RestClientResponseException e) {
            int status = e.getStatusCode().value();
            if (status == 404) {
                throw new BusinessException(ErrorCode.RESOURCE_NOT_FOUND);
            }
            if (status == 403) {
                throw new BusinessException(ErrorCode.CANVAS_ACCESS_DENIED);
            }
            throw failClosed(canvasId, e);
        } catch (RuntimeException e) {
            throw failClosed(canvasId, e);
        }
    }

    private BusinessException failClosed(Long canvasId, RuntimeException cause) {
        log.warn("canvas 호출 실패(canvasId={}): {}", canvasId, cause.toString());
        return new BusinessException(ErrorCode.INTERNAL_SERVER_ERROR);
    }

    private static boolean canEdit(String role) {
        String r = role.toLowerCase(Locale.ROOT);
        return r.equals("owner") || r.equals("edit");
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    record AccessEnvelope(Access data) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    record SnapshotEnvelope(CanvasSnapshotResponse data) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    record Access(boolean active, String role) {
    }
}
