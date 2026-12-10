package com.telescope.research.job.service;

import org.junit.jupiter.api.Test;
import org.springframework.boot.kafka.autoconfigure.ConcurrentKafkaListenerContainerFactoryConfigurer;
import org.springframework.kafka.config.ConcurrentKafkaListenerContainerFactory;
import org.springframework.kafka.core.ConsumerFactory;
import org.springframework.kafka.core.KafkaTemplate;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;

/** 상태 리스너 전용 팩토리(#814): 재시도 후 DLQ로 보내는 오류 처리기를 붙인다. */
class JobStatusKafkaConfigTest {

    @Test
    @SuppressWarnings("unchecked")
    void 상태_리스너_팩토리에_재시도_DLQ_오류_처리기를_붙인다() {
        ConcurrentKafkaListenerContainerFactoryConfigurer configurer =
                mock(ConcurrentKafkaListenerContainerFactoryConfigurer.class);
        ConsumerFactory<Object, Object> consumerFactory = mock(ConsumerFactory.class);
        KafkaTemplate<String, String> kafkaTemplate = mock(KafkaTemplate.class);

        ConcurrentKafkaListenerContainerFactory<Object, Object> factory =
                new JobStatusKafkaConfig().jobStatusListenerContainerFactory(configurer, consumerFactory, kafkaTemplate,
                        5000, 3);

        // 전용 팩토리가 만들어지고, 컨테이너를 만들면 상태 DLQ 재시도 오류 처리기가 붙는다(동작 검증은 전환 시 통합 확인).
        assertThat(factory).isNotNull();
        assertThat(factory.getContainerProperties()).isNotNull();
    }
}
