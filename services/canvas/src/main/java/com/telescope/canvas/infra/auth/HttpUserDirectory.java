package com.telescope.canvas.infra.auth;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.telescope.canvas.canvas.dto.UserRef;
import com.telescope.canvas.canvas.service.UserDirectory;
import com.telescope.common.auth.InternalApiKeyFilter;
import com.telescope.common.web.RequestIdInterceptor;
import io.micrometer.observation.ObservationRegistry;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

import java.net.http.HttpClient;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.Collection;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;

@Slf4j
@Component
public class HttpUserDirectory implements UserDirectory {

    private static final Duration CONNECT_TIMEOUT = Duration.ofSeconds(1);
    private static final Duration READ_TIMEOUT = Duration.ofSeconds(2);
    private static final int CACHE_LIMIT = 10_000;

    private final RestClient client;
    private final Duration cacheTtl;
    private final Clock clock;
    private final Map<Long, Cached> cache = new ConcurrentHashMap<>();

    @Autowired
    public HttpUserDirectory(@Value("${app.auth-service.base-url}") String baseUrl,
                             @Value("${app.internal-api-key:}") String apiKey,
                             @Value("${app.auth-service.user-cache-ttl:5m}") Duration cacheTtl,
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
        this.cacheTtl = cacheTtl;
        this.clock = Clock.systemUTC();
    }

    HttpUserDirectory(RestClient client, Duration cacheTtl, Clock clock) {
        this.client = client;
        this.cacheTtl = cacheTtl;
        this.clock = clock;
    }

    @Override
    public Map<Long, UserRef> names(Collection<Long> ids) {
        Instant now = clock.instant();
        Map<Long, UserRef> found = new HashMap<>();
        Set<Long> missing = new LinkedHashSet<>();
        for (Long id : ids) {
            if (id == null) {
                continue;
            }
            Cached hit = cache.get(id);
            if (hit != null && hit.expiresAt().isAfter(now)) {
                found.put(id, hit.ref());
            } else {
                missing.add(id);
            }
        }
        if (!missing.isEmpty()) {
            Map<Long, UserRef> fetched = find(missing);
            remember(fetched, now.plus(cacheTtl));
            found.putAll(fetched);
        }
        return found;
    }

    private void remember(Map<Long, UserRef> fetched, Instant expiresAt) {
        if (cacheTtl.isZero() || cacheTtl.isNegative()) {
            return;
        }
        if (cache.size() + fetched.size() > CACHE_LIMIT) {
            Instant now = clock.instant();
            cache.values().removeIf(c -> !c.expiresAt().isAfter(now));
            if (cache.size() + fetched.size() > CACHE_LIMIT) {
                cache.clear();
            }
        }
        fetched.forEach((id, ref) -> cache.put(id, new Cached(ref, expiresAt)));
    }

    @Override
    public Map<Long, UserRef> find(Collection<Long> ids) {
        Set<Long> distinct = new LinkedHashSet<>(ids);
        distinct.removeIf(Objects::isNull);
        if (distinct.isEmpty()) {
            return Map.of();
        }
        for (int attempt = 1; attempt <= 2; attempt++) {
            try {
                return toMap(fetch(distinct));
            } catch (RuntimeException e) {
                log.warn("auth 사용자 조회 실패({}회째): {}", attempt, e.toString());
            }
        }
        return Map.of();
    }

    private List<Person> fetch(Set<Long> ids) {
        Envelope body = client.get()
                .uri(uri -> uri.path("/internal/v1/users/summaries").queryParam("ids", ids.toArray()).build())
                .retrieve()
                .body(Envelope.class);
        return body == null || body.data() == null ? List.of() : body.data();
    }

    private static Map<Long, UserRef> toMap(List<Person> people) {
        Map<Long, UserRef> found = new HashMap<>();
        for (Person p : people) {
            found.put(p.id(), new UserRef(p.id(), p.name(), p.dept()));
        }
        return found;
    }

    private record Cached(UserRef ref, Instant expiresAt) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    record Envelope(List<Person> data) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    record Person(Long id, String name, String dept) {
    }
}
