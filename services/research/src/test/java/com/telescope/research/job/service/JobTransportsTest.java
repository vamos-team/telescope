package com.telescope.research.job.service;

import com.telescope.common.event.EventPublisher;
import com.telescope.research.job.entity.JobTransport;
import com.telescope.research.job.entity.JobType;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.context.properties.bind.Binder;
import org.springframework.boot.context.properties.source.MapConfigurationPropertySource;

import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/** 작업 종류별 전송 방식 설정을 읽고, 잘못 두면 기동을 멈추는지(#214). */
class JobTransportsTest {

    @Test
    void 설정의_종류_이름은_케밥_표기로_읽는다() {
        JobTransportProperties properties = bind(Map.of(
                "app.job.transport.card-plan", "kafka",
                "app.job.transport.analysis", "http"));

        assertThat(properties.of(JobType.CARD_PLAN)).isEqualTo(JobTransport.KAFKA);
        assertThat(properties.of(JobType.ANALYSIS)).isEqualTo(JobTransport.HTTP);
        assertThat(properties.of(JobType.PREDICTION)).isEqualTo(JobTransport.HTTP);
    }

    @Test
    void 설정이_없으면_모두_HTTP다() {
        JobTransports transports = new JobTransports(bind(Map.of()), publisher(false));

        for (JobType type : JobType.values()) {
            assertThat(transports.usesKafka(type)).isFalse();
        }
    }

    @Test
    void Kafka로_둔_종류는_요청_토픽이_정해져_있다() {
        JobTransports transports = new JobTransports(bind(Map.of("app.job.transport.card-plan", "kafka")), publisher(true));

        assertThat(transports.usesKafka(JobType.CARD_PLAN)).isTrue();
        assertThat(transports.requestTopic(JobType.CARD_PLAN)).isEqualTo("telescope.job.card-plan-requested");
        assertThat(transports.requestTopic(JobType.ANALYSIS)).isEqualTo("telescope.job.analysis-requested");
        assertThat(transports.requestTopic(JobType.PREDICTION)).isEqualTo("telescope.job.prediction-requested");
        assertThat(transports.requestTopic(JobType.DOCUMENT_PREPARATION))
                .isEqualTo("telescope.job.document-preparation-requested");
    }

    @Test
    void 자료_준비는_Kafka로_둘_수_있다() {
        JobTransports transports = new JobTransports(
                bind(Map.of("app.job.transport.document-preparation", "kafka")), publisher(true));

        assertThat(transports.usesKafka(JobType.DOCUMENT_PREPARATION)).isTrue();
    }

    @Test
    void 아직_옮길_수_없는_종류를_Kafka로_두면_기동하지_않는다() {
        assertThatThrownBy(() -> new JobTransports(bind(Map.of("app.job.transport.data-sync", "kafka")), publisher(true)))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("DATA_SYNC");
    }

    @Test
    void Kafka_주소_없이_Kafka로_두면_기동하지_않는다() {
        assertThatThrownBy(() -> new JobTransports(bind(Map.of("app.job.transport.card-plan", "kafka")), publisher(false)))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("KAFKA_BOOTSTRAP_SERVERS");
    }

    private static JobTransportProperties bind(Map<String, String> values) {
        return new Binder(new MapConfigurationPropertySource(values))
                .bind("app.job", JobTransportProperties.class)
                .orElseGet(() -> new JobTransportProperties(null));
    }

    @SuppressWarnings("unchecked")
    private static ObjectProvider<EventPublisher> publisher(boolean present) {
        ObjectProvider<EventPublisher> provider = mock(ObjectProvider.class);
        when(provider.getIfAvailable()).thenReturn(present ? mock(EventPublisher.class) : null);
        return provider;
    }
}
