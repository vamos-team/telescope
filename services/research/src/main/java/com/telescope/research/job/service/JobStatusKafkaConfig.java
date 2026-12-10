package com.telescope.research.job.service;

import com.telescope.common.event.ConditionalOnKafka;
import org.apache.kafka.common.TopicPartition;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.kafka.autoconfigure.ConcurrentKafkaListenerContainerFactoryConfigurer;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.kafka.config.ConcurrentKafkaListenerContainerFactory;
import org.springframework.kafka.core.ConsumerFactory;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.kafka.listener.DeadLetterPublishingRecoverer;
import org.springframework.kafka.listener.DefaultErrorHandler;
import org.springframework.util.backoff.FixedBackOff;

/**
 * 작업 상태 소비자({@link JobStatusListener}) 전용 Kafka 리스너 설정(#814, job-queue.md Q5).
 *
 * <p>결과 파일 읽기·결과 저장이 실패하면 간격을 둔 재시도 뒤에도 안 되면 그 상태 이벤트를 상태 DLQ 토픽으로 옮기고
 * 넘어간다(커밋). 작업을 FAILED로 바꾸지 않는다(job-shell이 성공한 결과를 research 저장 실패로 거짓 실패시키지 않게).
 * 작업은 RUNNING으로 남아 운영자가 DLQ로 조사하거나 멈춘 작업 감지가 다룬다.
 *
 * <p>이 오류 처리기는 상태 리스너 전용 컨테이너 팩토리에만 붙여, 다른 리스너(예: canvas 실시간 중계)의 기본 오류 처리에는
 * 영향을 주지 않는다. Kafka 주소가 있을 때만 켜진다.
 */
@Configuration
@ConditionalOnKafka
public class JobStatusKafkaConfig {

    /** 처리에 끝내 실패한 상태 이벤트를 옮기는 DLQ 토픽. infra `kafka-topics.yaml`에 만들어 둔다. */
    public static final String STATUS_DLQ_TOPIC = "telescope.job.status-dlq";
    static final String FACTORY = "jobStatusListenerContainerFactory";

    /**
     * 상태 리스너 전용 컨테이너 팩토리. Boot 기본값(소비자 설정·RECORD 커밋·추적 ID)을 그대로 물려받고, 오류 처리기만 바꾼다.
     *
     * @param retryIntervalMs 재시도 간격(밀리초)
     * @param retryMax        재시도 횟수. 이만큼 더 시도한 뒤에도 실패하면 DLQ로 옮긴다
     */
    @Bean(FACTORY)
    ConcurrentKafkaListenerContainerFactory<Object, Object> jobStatusListenerContainerFactory(
            ConcurrentKafkaListenerContainerFactoryConfigurer configurer,
            ConsumerFactory<Object, Object> consumerFactory,
            KafkaTemplate<String, String> kafkaTemplate,
            @Value("${app.job.status-retry-interval-ms:5000}") long retryIntervalMs,
            @Value("${app.job.status-retry-max:3}") long retryMax) {
        ConcurrentKafkaListenerContainerFactory<Object, Object> factory = new ConcurrentKafkaListenerContainerFactory<>();
        configurer.configure(factory, consumerFactory);
        // 상태 DLQ 토픽의 파티션 수를 몰라도 되도록 파티션을 지정하지 않는다(브로커가 고른다).
        DeadLetterPublishingRecoverer recoverer = new DeadLetterPublishingRecoverer(
                kafkaTemplate, (record, exception) -> new TopicPartition(STATUS_DLQ_TOPIC, -1));
        factory.setCommonErrorHandler(new DefaultErrorHandler(recoverer, new FixedBackOff(retryIntervalMs, retryMax)));
        return factory;
    }
}
