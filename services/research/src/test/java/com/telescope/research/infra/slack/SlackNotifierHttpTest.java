package com.telescope.research.infra.slack;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.content;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withServerError;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

/** 웹훅 호출 규약(주소, JSON 본문)과, 실패해도 주소가 예외 메시지에 새지 않는지. */
class SlackNotifierHttpTest {

    static final String URL = "https://hooks.example.test/services/SECRET-PATH";

    MockRestServiceServer server;
    SlackNotifierHttp notifier;

    @BeforeEach
    void setUp() {
        RestClient.Builder builder = RestClient.builder();
        server = MockRestServiceServer.bindTo(builder).build();
        notifier = new SlackNotifierHttp(builder.build(), URL);
    }

    @Test
    void 웹훅_주소로_text_JSON을_POST한다() {
        server.expect(requestTo(URL))
                .andExpect(method(HttpMethod.POST))
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andExpect(content().json("{\"text\":\"안녕\"}"))
                .andRespond(withSuccess("ok", MediaType.TEXT_PLAIN));

        notifier.send("안녕");

        server.verify();
    }

    @Test
    void 블록이_있으면_text와_blocks를_함께_보낸다() {
        server.expect(requestTo(URL))
                .andExpect(content().json("{\"text\":\"요약\",\"blocks\":[{\"type\":\"header\"}]}"))
                .andRespond(withSuccess("ok", MediaType.TEXT_PLAIN));

        notifier.send(new SlackMessage("요약", java.util.List.of(java.util.Map.of("type", "header"))));

        server.verify();
    }

    @Test
    void 블록이_없으면_blocks를_보내지_않는다() {
        server.expect(requestTo(URL))
                .andExpect(content().string(org.hamcrest.Matchers.not(org.hamcrest.Matchers.containsString("blocks"))))
                .andRespond(withSuccess("ok", MediaType.TEXT_PLAIN));

        notifier.send("안녕");

        server.verify();
    }

    @Test
    void 전송이_실패하면_예외를_올리되_주소는_메시지에_싣지_않는다() {
        server.expect(requestTo(URL)).andRespond(withServerError());

        assertThatThrownBy(() -> notifier.send("안녕"))
                .isInstanceOf(IllegalStateException.class)
                .satisfies(e -> assertThat(e.getMessage()).doesNotContain("SECRET-PATH").doesNotContain("hooks.example"));
    }
}
