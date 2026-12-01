package com.telescope.common.event;

import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import static org.assertj.core.api.Assertions.assertThat;

/** 주소 설정의 모양(없음·빈 값·쉼표 문자열·YAML 목록)별로 Kafka를 켜는지 본다(#213). 브로커 없이 조건만 본다. */
class KafkaConfiguredConditionTest {

    @Configuration
    static class WithMarker {
        @Bean
        @ConditionalOnKafka
        String kafkaMarker() {
            return "on";
        }
    }

    private final ApplicationContextRunner runner = new ApplicationContextRunner().withUserConfiguration(WithMarker.class);

    @Test
    void 설정이_없거나_비었거나_공백이면_끈다() {
        runner.run(context -> assertThat(context).doesNotHaveBean("kafkaMarker"));
        runner.withPropertyValues("spring.kafka.bootstrap-servers=")
                .run(context -> assertThat(context).doesNotHaveBean("kafkaMarker"));
        runner.withPropertyValues("spring.kafka.bootstrap-servers=  ")
                .run(context -> assertThat(context).doesNotHaveBean("kafkaMarker"));
    }

    @Test
    void 쉼표로_이은_주소면_켠다() {
        runner.withPropertyValues("spring.kafka.bootstrap-servers=kafka-0:9092,kafka-1:9092")
                .run(context -> assertThat(context).hasBean("kafkaMarker"));
    }

    @Test
    void YAML_목록으로_준_주소면_켠다() {
        // YAML 목록은 부모 키 없이 bootstrap-servers[0], [1] 키로만 들어온다
        runner.withPropertyValues("spring.kafka.bootstrap-servers[0]=kafka-0:9092",
                        "spring.kafka.bootstrap-servers[1]=kafka-1:9092")
                .run(context -> assertThat(context).hasBean("kafkaMarker"));
    }

    @Test
    void 목록이_모두_비어_있으면_끈다() {
        runner.withPropertyValues("spring.kafka.bootstrap-servers[0]=")
                .run(context -> assertThat(context).doesNotHaveBean("kafkaMarker"));
    }
}
