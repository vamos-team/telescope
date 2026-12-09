package com.telescope.common.event;

import org.apache.kafka.clients.consumer.ConsumerConfig;
import org.apache.kafka.clients.producer.ProducerConfig;
import org.apache.kafka.common.serialization.StringDeserializer;
import org.apache.kafka.common.serialization.StringSerializer;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.autoconfigure.AutoConfiguration;
import org.springframework.boot.autoconfigure.condition.ConditionalOnClass;
import org.springframework.boot.autoconfigure.condition.ConditionalOnMissingBean;
import org.springframework.boot.kafka.autoconfigure.DefaultKafkaConsumerFactoryCustomizer;
import org.springframework.boot.kafka.autoconfigure.DefaultKafkaProducerFactoryCustomizer;
import org.springframework.context.annotation.Bean;
import org.springframework.kafka.config.ContainerCustomizer;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.kafka.listener.ConcurrentMessageListenerContainer;
import org.springframework.kafka.listener.ContainerProperties;
import org.springframework.kafka.listener.RecordInterceptor;

import java.time.Clock;
import java.util.Map;

/**
 * Kafka 공통 기본값(#213). Kafka를 쓰는 서비스(spring-kafka가 있고 주소가 설정됨)에서만 켜진다.
 *
 * <ul>
 *   <li>프로듀서: 멱등({@code enable.idempotence=true}, {@code acks=all}). 재시도해도 같은 메시지가 두 번 쌓이지 않는다.</li>
 *   <li>컨슈머: 자동 커밋을 끄고 메시지 하나를 처리한 뒤 오프셋을 커밋한다({@code AckMode.RECORD}). 처리 중 죽으면 다시 받는다.
 *       새 그룹은 처음부터 읽는다({@code earliest}) — 그룹이 생기기 전에 쌓인 메시지를 놓치지 않게.</li>
 *   <li>키·값은 문자열이다. 값은 {@link EventJson}이 봉투 JSON으로 바꾼다.</li>
 *   <li>추적 ID: 보낼 때 헤더에 싣고({@link EventPublisher}), 받을 때 로그 문맥에 넣는다({@link TraceIdRecordInterceptor}).</li>
 * </ul>
 * 이 값은 서비스 설정({@code spring.kafka.*})보다 우선한다. 서비스마다 다르게 두지 않으려는 것이다.
 * 지표(컨슈머 지연 포함)는 Actuator가 있으면 Boot가 클라이언트 지표를 붙인다.
 *
 * <p><b>브로커 대수(#214, 2026-12-09 결정)</b>: 지금은 브로커 1대·복제본 1이다(시연 단계). 이 기본값은 브로커 대수와
 * 상관없이 맞게 두었다. {@code acks=all}은 복제본이 늘면 그대로 "사본 여럿에 쓰인 뒤 성공"이 되므로, 브로커를 늘려도
 * 이 클래스는 고치지 않는다.
 * <ul>
 *   <li>늘려야 하는 때: 사내 실사용(운영) 투입, 작업 종류를 Kafka로 켜 사용자가 쓰기 시작할 때, 브로커 재시작·디스크
 *       장애로 서비스가 멈춘 일이 생겼을 때. 1대면 브로커가 멈추는 동안 캔버스 실시간 전달과 새 작업이 멈추고,
 *       볼륨을 잃으면 처리 전 요청이 사라진다.</li>
 *   <li>고칠 곳(infra): {@code infra/k8s/kafka.yaml}(브로커 3대·쿼럼·광고 주소·내부 토픽 복제),
 *       {@code infra/k8s/kafka-topics.yaml}(토픽 복제본 3·{@code min.insync.replicas=2}), 서비스의
 *       {@code KAFKA_BOOTSTRAP_SERVERS}(브로커 목록). 자세한 값은 {@code docs/backend/job-queue.md} 11장.</li>
 *   <li>고객사 설치: 브로커 주소·보안(SASL/TLS)은 설정으로만 받는다. 보안 설정은 아직 없고 설치를 준비할 때 여기에 더한다.</li>
 * </ul>
 */
@AutoConfiguration
@ConditionalOnClass(KafkaTemplate.class)
@ConditionalOnKafka
public class KafkaEventAutoConfiguration {

    /** 프로듀서를 멱등·문자열 직렬화로 맞춘다. */
    @Bean
    DefaultKafkaProducerFactoryCustomizer telescopeProducerDefaults() {
        return factory -> factory.updateConfigs(Map.of(
                ProducerConfig.ENABLE_IDEMPOTENCE_CONFIG, true,
                ProducerConfig.ACKS_CONFIG, "all",
                ProducerConfig.KEY_SERIALIZER_CLASS_CONFIG, StringSerializer.class,
                ProducerConfig.VALUE_SERIALIZER_CLASS_CONFIG, StringSerializer.class));
    }

    /** 컨슈머를 수동 커밋·처음부터 읽기·문자열 역직렬화로 맞춘다. */
    @Bean
    DefaultKafkaConsumerFactoryCustomizer telescopeConsumerDefaults() {
        return factory -> factory.updateConfigs(Map.of(
                ConsumerConfig.ENABLE_AUTO_COMMIT_CONFIG, false,
                ConsumerConfig.AUTO_OFFSET_RESET_CONFIG, "earliest",
                ConsumerConfig.KEY_DESERIALIZER_CLASS_CONFIG, StringDeserializer.class,
                ConsumerConfig.VALUE_DESERIALIZER_CLASS_CONFIG, StringDeserializer.class));
    }

    /** 리스너 컨테이너가 메시지 하나를 처리한 뒤 커밋하게 한다. */
    @Bean
    ContainerCustomizer<Object, Object, ConcurrentMessageListenerContainer<Object, Object>> telescopeContainerDefaults() {
        return container -> container.getContainerProperties().setAckMode(ContainerProperties.AckMode.RECORD);
    }

    /** 받은 메시지의 추적 ID를 로그 문맥에 넣는다. 서비스가 다른 인터셉터를 두면 그것을 쓴다. */
    @Bean
    @ConditionalOnMissingBean(RecordInterceptor.class)
    RecordInterceptor<Object, Object> traceIdRecordInterceptor() {
        return new TraceIdRecordInterceptor();
    }

    /** 공통 봉투로 이벤트를 보내는 발행기. */
    @Bean
    @ConditionalOnMissingBean
    EventPublisher eventPublisher(KafkaTemplate<String, String> kafkaTemplate, ObjectProvider<Clock> clock) {
        return new EventPublisher(kafkaTemplate, clock.getIfAvailable(Clock::systemUTC));
    }
}
