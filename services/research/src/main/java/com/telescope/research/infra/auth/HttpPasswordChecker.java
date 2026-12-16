package com.telescope.research.infra.auth;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import lombok.extern.slf4j.Slf4j;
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
            throw new BusinessException(ErrorCode.LOGIN_LOCKED);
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

    /** auth 응답 봉투({@code ApiResponse}) 중 필요한 칸. */
    record Envelope(Result data) {
    }

    record Result(boolean matched) {
    }
}
