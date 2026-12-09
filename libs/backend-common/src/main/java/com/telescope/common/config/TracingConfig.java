package com.telescope.common.config;

import io.micrometer.observation.ObservationPredicate;
import io.micrometer.tracing.exporter.SpanExportingPredicate;
import io.opentelemetry.api.OpenTelemetry;
import io.opentelemetry.instrumentation.logback.appender.v1_0.OpenTelemetryAppender;
import org.springframework.beans.factory.InitializingBean;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/** 요청 추적에서 지표 수집·상태 확인·보안 필터·스케줄러처럼 따라갈 필요가 없는 구간을 뺀다. */
@Configuration
public class TracingConfig {

    @Bean
    InitializingBean connectLogAppender(ObjectProvider<OpenTelemetry> openTelemetry) {
        return () -> openTelemetry.ifAvailable(OpenTelemetryAppender::install);
    }

    @Bean
    ObservationPredicate skipInternalObservations() {
        return (name, context) -> !name.startsWith("spring.security") && !name.startsWith("tasks.scheduled");
    }

    @Bean
    SpanExportingPredicate skipActuatorSpans() {
        return span -> !String.valueOf(span.getTags().get("uri")).startsWith("/actuator");
    }
}
