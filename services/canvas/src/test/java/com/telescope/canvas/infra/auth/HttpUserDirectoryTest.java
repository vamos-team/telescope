package com.telescope.canvas.infra.auth;

import com.telescope.canvas.canvas.dto.UserRef;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.ExpectedCount;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.Arrays;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withServerError;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

class HttpUserDirectoryTest {

    private final RestClient.Builder builder = RestClient.builder().baseUrl("http://auth");
    private final MockRestServiceServer server = MockRestServiceServer.bindTo(builder).build();
    private final MovableClock clock = new MovableClock();
    private final HttpUserDirectory directory = new HttpUserDirectory(builder.build(), Duration.ofMinutes(5), clock);

    private static final String KIM = "{\"data\":[{\"id\":1,\"name\":\"김\",\"dept\":\"재무\"}],\"error\":null}";

    @Test
    void auth_응답을_이름_표로_바꾼다() {
        server.expect(requestTo("http://auth/internal/v1/users/summaries?ids=1&ids=2"))
                .andExpect(method(HttpMethod.GET))
                .andRespond(withSuccess("{\"data\":[{\"id\":1,\"name\":\"김\",\"dept\":\"재무\"}],\"error\":null}",
                        MediaType.APPLICATION_JSON));

        Map<Long, UserRef> found = directory.find(List.of(1L, 2L));

        assertThat(found).containsExactly(Map.entry(1L, new UserRef(1L, "김", "재무")));
        server.verify();
    }

    @Test
    void auth가_실패하면_한_번_더_시도하고_그래도_실패하면_빈_표() {
        server.expect(ExpectedCount.times(2), requestTo("http://auth/internal/v1/users/summaries?ids=1"))
                .andRespond(withServerError());

        assertThat(directory.find(List.of(1L))).isEmpty();
        server.verify();
    }

    @Test
    void 조회할_ID가_없으면_부르지_않는다() {
        assertThat(directory.find(Arrays.asList((Long) null))).isEmpty();
        server.verify();
    }

    @Test
    void 유지_시간_안에는_이름을_다시_묻지_않는다() {
        server.expect(ExpectedCount.once(), requestTo("http://auth/internal/v1/users/summaries?ids=1"))
                .andRespond(withSuccess(KIM, MediaType.APPLICATION_JSON));

        directory.names(List.of(1L));
        clock.advance(Duration.ofMinutes(4));
        Map<Long, UserRef> again = directory.names(List.of(1L));

        assertThat(again).containsExactly(Map.entry(1L, new UserRef(1L, "김", "재무")));
        server.verify();
    }

    @Test
    void 유지_시간이_지나면_다시_묻는다() {
        server.expect(ExpectedCount.times(2), requestTo("http://auth/internal/v1/users/summaries?ids=1"))
                .andRespond(withSuccess(KIM, MediaType.APPLICATION_JSON));

        directory.names(List.of(1L));
        clock.advance(Duration.ofMinutes(5));
        directory.names(List.of(1L));

        server.verify();
    }

    @Test
    void 기억하지_않은_사람만_묻는다() {
        server.expect(requestTo("http://auth/internal/v1/users/summaries?ids=1"))
                .andRespond(withSuccess(KIM, MediaType.APPLICATION_JSON));
        server.expect(requestTo("http://auth/internal/v1/users/summaries?ids=2"))
                .andRespond(withSuccess("{\"data\":[{\"id\":2,\"name\":\"이\",\"dept\":\"전략\"}],\"error\":null}",
                        MediaType.APPLICATION_JSON));

        directory.names(List.of(1L));
        Map<Long, UserRef> both = directory.names(List.of(1L, 2L));

        assertThat(both).containsOnlyKeys(1L, 2L);
        server.verify();
    }

    @Test
    void 없는_사람과_실패한_조회는_기억하지_않는다() {
        server.expect(ExpectedCount.times(2), requestTo("http://auth/internal/v1/users/summaries?ids=9"))
                .andRespond(withServerError());
        server.expect(requestTo("http://auth/internal/v1/users/summaries?ids=9"))
                .andRespond(withSuccess("{\"data\":[],\"error\":null}", MediaType.APPLICATION_JSON));
        server.expect(requestTo("http://auth/internal/v1/users/summaries?ids=9"))
                .andRespond(withSuccess("{\"data\":[],\"error\":null}", MediaType.APPLICATION_JSON));

        assertThat(directory.names(List.of(9L))).isEmpty();
        assertThat(directory.names(List.of(9L))).isEmpty();
        assertThat(directory.names(List.of(9L))).isEmpty();
        server.verify();
    }

    @Test
    void 존재_확인용_조회는_기억한_값을_쓰지_않는다() {
        server.expect(ExpectedCount.times(2), requestTo("http://auth/internal/v1/users/summaries?ids=1"))
                .andRespond(withSuccess(KIM, MediaType.APPLICATION_JSON));

        directory.names(List.of(1L));
        directory.find(List.of(1L));

        server.verify();
    }

    private static final class MovableClock extends Clock {
        private Instant now = Instant.parse("2026-12-16T00:00:00Z");

        void advance(Duration d) {
            now = now.plus(d);
        }

        @Override
        public ZoneOffset getZone() {
            return ZoneOffset.UTC;
        }

        @Override
        public Clock withZone(java.time.ZoneId zone) {
            return this;
        }

        @Override
        public Instant instant() {
            return now;
        }
    }
}
