package com.telescope.research.infra.auth;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.exception.RetryAfterException;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.content;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withStatus;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

/** research → auth 비밀번호 재확인 호출(#986). auth 응답을 흉내 내 결과·잠금·장애를 어떻게 바꾸는지 본다. */
class HttpPasswordCheckerTest {

    static final String URL = "http://auth/internal/v1/users/7/password-check";

    MockRestServiceServer server;
    HttpPasswordChecker checker;

    @BeforeEach
    void setUp() {
        RestClient.Builder builder = RestClient.builder().baseUrl("http://auth");
        server = MockRestServiceServer.bindTo(builder).build();
        checker = new HttpPasswordChecker(builder.build());
    }

    @Test
    void 맞으면_통과하고_틀리면_S001() {
        server.expect(requestTo(URL)).andExpect(method(HttpMethod.POST)).andExpect(content().json("{\"password\":\"pw\"}"))
                .andRespond(withSuccess("{\"data\":{\"matched\":true},\"error\":null}", MediaType.APPLICATION_JSON));
        assertThatCode(() -> checker.verify(7L, "pw")).doesNotThrowAnyException();

        server.reset();
        server.expect(requestTo(URL)).andRespond(withSuccess("{\"data\":{\"matched\":false},\"error\":null}", MediaType.APPLICATION_JSON));
        assertThatThrownBy(() -> checker.verify(7L, "x"))
                .satisfies(e -> assertThat(((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.PASSWORD_MISMATCH));
    }

    @Test
    void 잠금이면_auth의_남은_시간을_그대로_넘긴다() {
        HttpHeaders headers = new HttpHeaders();
        headers.set(HttpHeaders.RETRY_AFTER, "321");
        server.expect(requestTo(URL)).andRespond(withStatus(HttpStatus.TOO_MANY_REQUESTS).headers(headers));

        assertThatThrownBy(() -> checker.verify(7L, "x")).isInstanceOfSatisfying(RetryAfterException.class, e -> {
            assertThat(e.getErrorCode()).isEqualTo(ErrorCode.LOGIN_LOCKED);
            assertThat(e.getRetryAfterSeconds()).isEqualTo(321);
        });
    }

    @Test
    void auth에_닿지_못하면_S004() {
        server.expect(requestTo(URL)).andRespond(withStatus(HttpStatus.SERVICE_UNAVAILABLE));
        assertThatThrownBy(() -> checker.verify(7L, "x"))
                .satisfies(e -> assertThat(((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.AI_SETTING_DEPENDENCY_UNAVAILABLE));
    }
}
