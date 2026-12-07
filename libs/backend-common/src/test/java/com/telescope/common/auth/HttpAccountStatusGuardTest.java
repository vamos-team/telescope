package com.telescope.common.auth;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.concurrent.atomic.AtomicReference;

import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.springframework.test.web.client.ExpectedCount.once;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.header;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withServerError;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withStatus;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

/** auth 내부 API로 회원 상태를 보는 검사(#516): 상태별 결과, 캐시 시간, auth 장애 때 마지막 결과 사용. */
class HttpAccountStatusGuardTest {

    static final String URL = "http://auth/internal/v1/users/7/status";

    MockRestServiceServer server;
    AtomicReference<Instant> now = new AtomicReference<>(Instant.parse("2026-12-07T00:00:00Z"));
    HttpAccountStatusGuard guard;

    @BeforeEach
    void setUp() {
        RestClient.Builder builder = RestClient.builder().baseUrl("http://auth").defaultHeader(InternalApiKeyFilter.HEADER, "k");
        server = MockRestServiceServer.bindTo(builder).build();
        Clock clock = new Clock() {
            @Override public ZoneOffset getZone() { return ZoneOffset.UTC; }
            @Override public Clock withZone(java.time.ZoneId zone) { return this; }
            @Override public Instant instant() { return now.get(); }
        };
        guard = new HttpAccountStatusGuard(builder.build(), Duration.ofSeconds(5), clock);
    }

    @Test
    void 승인된_회원은_통과하고_캐시_시간_안에는_다시_묻지_않는다() {
        server.expect(once(), requestTo(URL)).andExpect(header(InternalApiKeyFilter.HEADER, "k"))
                .andRespond(withSuccess(status("APPROVED"), MediaType.APPLICATION_JSON));

        guard.check(7L, null);
        now.set(now.get().plusSeconds(4));
        guard.check(7L, null);

        server.verify();
    }

    @Test
    void 캐시_시간이_지나면_다시_물어_강퇴를_반영한다() {
        server.expect(once(), requestTo(URL)).andRespond(withSuccess(status("APPROVED"), MediaType.APPLICATION_JSON));
        server.expect(once(), requestTo(URL)).andRespond(withSuccess(status("REMOVED"), MediaType.APPLICATION_JSON));

        guard.check(7L, null);
        now.set(now.get().plusSeconds(5));

        assertError(ErrorCode.ACCOUNT_REMOVED);
        server.verify();
    }

    @Test
    void 승인됨이_아니면_모두_A009다() {
        // 강퇴 뒤 재신청해 승인 대기가 된 회원도 예전 토큰으로는 쓸 수 없다
        server.expect(once(), requestTo(URL)).andRespond(withSuccess(status("PENDING"), MediaType.APPLICATION_JSON));

        assertError(ErrorCode.ACCOUNT_REMOVED);
    }

    @Test
    void 없는_회원이면_A002다() {
        server.expect(once(), requestTo(URL)).andRespond(withStatus(HttpStatus.NOT_FOUND));

        assertError(ErrorCode.UNAUTHENTICATED);
    }

    @Test
    void auth에_닿지_않으면_마지막_결과를_쓰고_받은_적이_없으면_통과한다() {
        server.expect(once(), requestTo(URL)).andRespond(withServerError());
        server.expect(once(), requestTo(URL)).andRespond(withSuccess(status("REMOVED"), MediaType.APPLICATION_JSON));
        server.expect(once(), requestTo(URL)).andRespond(withServerError());

        assertThatCode(() -> guard.check(7L, null)).doesNotThrowAnyException();  // 받은 적 없음: 통과
        now.set(now.get().plusSeconds(5));
        assertError(ErrorCode.ACCOUNT_REMOVED);                            // 강퇴를 받음
        now.set(now.get().plusSeconds(5));
        assertError(ErrorCode.ACCOUNT_REMOVED);                            // 장애: 마지막 결과(강퇴) 유지
        server.verify();
    }

    @Test
    void 다시_승인돼도_강퇴_전에_받은_토큰은_A002다() {
        Instant removedAt = Instant.parse("2026-12-06T10:00:00.500Z");
        server.expect(once(), requestTo(URL)).andRespond(withSuccess(
                "{\"data\":{\"id\":7,\"status\":\"APPROVED\",\"removedAt\":\"2026-12-06T10:00:00.500Z\"},\"error\":null}",
                MediaType.APPLICATION_JSON));

        // 강퇴와 같은 초에 받은 토큰도 강퇴 전으로 본다(iat는 초 단위)
        assertError(ErrorCode.UNAUTHENTICATED, removedAt.minusSeconds(60));
        assertError(ErrorCode.UNAUTHENTICATED, Instant.parse("2026-12-06T10:00:00Z"));
        assertThatCode(() -> guard.check(7L, Instant.parse("2026-12-06T10:00:01Z"))).doesNotThrowAnyException();
        assertThatCode(() -> guard.check(7L, null)).doesNotThrowAnyException();  // 발급 시각을 모르면 보지 않는다
        server.verify();
    }

    private void assertError(ErrorCode code) {
        assertError(code, null);
    }

    private void assertError(ErrorCode code, Instant issuedAt) {
        assertThatThrownBy(() -> guard.check(7L, issuedAt)).isInstanceOf(BusinessException.class)
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(code);
    }

    private static String status(String status) {
        return "{\"data\":{\"id\":7,\"status\":\"" + status + "\"},\"error\":null}";
    }
}
