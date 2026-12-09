package com.telescope.research.infra.retrieval;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class RetrievalClientConfigTest {
    private final ApplicationContextRunner runner = new ApplicationContextRunner()
            .withBean(io.micrometer.observation.ObservationRegistry.class, () -> io.micrometer.observation.ObservationRegistry.NOOP)
            .withUserConfiguration(RetrievalClientConfig.class);

    @Test
    void 기본은_실제결과를_흉내내지_않고_조회불가로_거절한다() {
        runner.run(context -> {
            assertThat(context).hasSingleBean(RetrievalClient.class);
            var client = context.getBean(RetrievalClient.class);
            assertThat(client).isInstanceOf(RetrievalClientStub.class);
            assertThatThrownBy(() -> client.search(RetrievalFixtures.VERSION, "매출"))
                    .extracting("errorCode").isEqualTo(com.telescope.common.exception.ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
        });
    }

    @Test
    void http를_명시하면_실제클라이언트를_만든다() {
        http().run(context -> assertThat(context.getBean(RetrievalClient.class)).isInstanceOf(HttpRetrievalClient.class));
    }

    @ParameterizedTest
    @ValueSource(strings = {"infra.retrieval-client.api-key=", "infra.retrieval-client.base-url=",
            "infra.retrieval-client.base-url=file:///tmp/db", "infra.retrieval-client.read-timeout=0s",
            "infra.retrieval-client.mode=typo", "infra.retrieval-client.max-concurrent=0", "infra.retrieval-client.max-wait=-1s"})
    void 잘못된_설정은_가짜구현으로_대신하지_않고_기동을_실패시킨다(String property) {
        http().withPropertyValues(property).run(context -> assertThat(context).hasFailed());
    }

    @Test
    void 설정_출력에서_키를_가린다() {
        http().run(context -> assertThat(context.getBean(RetrievalClientProperties.class).toString())
                .doesNotContain("secret-266"));
    }

    private ApplicationContextRunner http() {
        return runner.withPropertyValues("infra.retrieval-client.mode=http",
                "infra.retrieval-client.base-url=http://retrieval:8000", "infra.retrieval-client.api-key=secret-266");
    }
}
