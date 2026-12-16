package com.telescope.research.infra.auth;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.exception.RetryAfterException;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.web.client.HttpClientErrorException;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import java.util.Map;

/**
 * auth 내부 API({@code POST /internal/v1/users/{id}/password-check})로 비밀번호를 확인한다(#986).
 * 잠금·실패 횟수는 auth가 로그인과 같은 규칙으로 센다. 비밀번호는 요청 본문으로만 보내고 로그에 남기지 않는다.
 */
@Slf4j
public class HttpPasswordChecker implements PasswordChecker {

    static final String PATH = "/internal/v1/users/{id}/password-check";
    static final long DEFAULT_RETRY_AFTER_SECONDS = 600;

    private final RestClient client;

    public HttpPasswordChecker(RestClient client) {
        this.client = client;
    }

    @Override
    public void verify(Long userId, String password) {
        Envelope body;
        try {
            body = client.post().uri(PATH, userId).contentType(MediaType.APPLICATION_JSON)
                    .body(Map.of("password", password)).retrieve().body(Envelope.class);
        } catch (HttpClientErrorException.TooManyRequests e) {
            // auth가 알려 준 남은 시간을 그대로 넘긴다(공통 처리기가 Retry-After 헤더로 돌려준다, #999 리뷰)
            throw new RetryAfterException(ErrorCode.LOGIN_LOCKED, retryAfter(e));
        } catch (HttpClientErrorException.NotFound e) {
            throw new BusinessException(ErrorCode.UNAUTHENTICATED);
        } catch (RestClientException e) {
            log.warn("auth 비밀번호 확인 실패(user {}): {}", userId, e.getClass().getSimpleName());
            throw new BusinessException(ErrorCode.AI_SETTING_DEPENDENCY_UNAVAILABLE);
        }
        if (body == null || body.data() == null || !body.data().matched()) {
            throw new BusinessException(ErrorCode.PASSWORD_MISMATCH);
        }
    }

    /** 잠금 응답의 {@code Retry-After}(초). 없거나 읽지 못하면 로그인 잠금 기본값(10분)으로 본다. */
    static long retryAfter(HttpClientErrorException e) {
        String raw = e.getResponseHeaders() == null ? null : e.getResponseHeaders().getFirst(HttpHeaders.RETRY_AFTER);
        try {
            return raw == null ? DEFAULT_RETRY_AFTER_SECONDS : Long.parseLong(raw.trim());
        } catch (NumberFormatException ignored) {
            return DEFAULT_RETRY_AFTER_SECONDS;
        }
    }

    /** auth 응답 봉투({@code ApiResponse}) 중 필요한 칸. */
    record Envelope(Result data) {
    }

    record Result(boolean matched) {
    }
}
