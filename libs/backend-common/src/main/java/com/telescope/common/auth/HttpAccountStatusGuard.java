package com.telescope.common.auth;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import lombok.extern.slf4j.Slf4j;
import org.springframework.web.client.HttpClientErrorException;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/**
 * auth 내부 API({@code GET /internal/v1/users/{id}/status})로 회원 상태를 확인한다(#516). canvas · research가 쓴다.
 *
 * <p>요청마다 auth를 부르지 않도록 회원별 결과를 {@code ttl}(기본 5초) 동안 기억한다. 강퇴는 늦어도 이 시간 안에 반영된다.
 *
 * <p>auth에 닿지 않으면(네트워크 오류 · 5xx) 마지막으로 받은 결과를 그대로 쓰고, 받은 적이 없으면 통과시킨다.
 * auth가 잠깐 내려가도 이미 로그인한 사람들의 작업이 멈추지 않게 하려는 것이다(토큰 검증은 그대로 한다).
 * 실패한 뒤에도 {@code ttl} 동안은 다시 부르지 않아, auth 장애 때 요청마다 시간 제한을 기다리지 않는다.
 */
@Slf4j
public class HttpAccountStatusGuard implements AccountStatusGuard {

    static final String PATH = "/internal/v1/users/{id}/status";
    private static final String APPROVED = "APPROVED";

    private final RestClient client;
    private final Duration ttl;
    private final Clock clock;
    private final Map<Long, Entry> cache = new ConcurrentHashMap<>();

    public HttpAccountStatusGuard(RestClient client, Duration ttl, Clock clock) {
        this.client = client;
        this.ttl = ttl;
        this.clock = clock;
    }

    @Override
    public void check(Long userId) {
        Instant now = clock.instant();
        Entry entry = cache.get(userId);
        if (entry == null || !now.isBefore(entry.checkedAt().plus(ttl))) {
            entry = fetch(userId, entry, now);
            cache.put(userId, entry);
        }
        switch (entry.state()) {
            case ACTIVE -> { }
            case INACTIVE -> throw new BusinessException(ErrorCode.ACCOUNT_REMOVED);
            case MISSING -> throw new BusinessException(ErrorCode.UNAUTHENTICATED);
        }
    }

    private Entry fetch(Long userId, Entry previous, Instant now) {
        try {
            Envelope body = client.get().uri(PATH, userId).retrieve().body(Envelope.class);
            String status = body == null || body.data() == null ? null : body.data().status();
            if (status == null) {
                throw new RestClientException("응답에 상태가 없습니다");
            }
            return new Entry(APPROVED.equals(status) ? State.ACTIVE : State.INACTIVE, now);
        } catch (HttpClientErrorException.NotFound e) {
            return new Entry(State.MISSING, now);
        } catch (RestClientException e) {
            State kept = previous == null ? State.ACTIVE : previous.state();
            log.warn("auth 회원 상태 조회 실패(user {}): {}. {} 결과를 씁니다", userId, e.toString(),
                    previous == null ? "받은 적이 없어 통과" : "마지막");
            return new Entry(kept, now);
        }
    }

    private enum State { ACTIVE, INACTIVE, MISSING }

    private record Entry(State state, Instant checkedAt) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    record Envelope(Status data) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    record Status(Long id, String status) {
    }
}
