package com.telescope.common.event;

import com.telescope.common.CommonTestApplication;
import com.telescope.common.web.RequestIdFilter;
import io.micrometer.core.instrument.MeterRegistry;
import org.apache.kafka.clients.admin.AdminClient;
import org.apache.kafka.clients.admin.AdminClientConfig;
import org.apache.kafka.clients.admin.NewTopic;
import org.apache.kafka.clients.consumer.Consumer;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.clients.consumer.ConsumerRecords;
import org.apache.kafka.clients.producer.ProducerConfig;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.slf4j.MDC;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.kafka.config.KafkaListenerEndpointRegistry;
import org.springframework.kafka.core.ConsumerFactory;
import org.springframework.kafka.core.ProducerFactory;
import org.springframework.kafka.listener.ContainerProperties;
import org.springframework.kafka.listener.MessageListenerContainer;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.kafka.KafkaContainer;

import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * 실제 브로커(Testcontainers, 인프라와 같은 apache/kafka:3.9.0)로 공통 기본값을 확인한다(#213).
 * 인프라는 토픽 자동 생성을 꺼 두므로 테스트도 토픽을 미리 만든다.
 */
@Testcontainers
@SpringBootTest(classes = CommonTestApplication.class)
@Import(KafkaEventIntegrationTest.ListenerConfig.class)
class KafkaEventIntegrationTest {

    static final String ORDER_TOPIC = Topics.of("test", "ordered");
    static final String LISTENER_TOPIC = Topics.of("test", "listened");

    // apache/kafka 3.9는 KRaft 컨트롤러 리스너의 광고 주소도 검사하는데, Testcontainers(2.0.5)는 컨트롤러를 0.0.0.0에
    // 묶고 광고 주소에 넣지 않아 "nonroutable meta-address 0.0.0.0"으로 종료한다. 단일 브로커라 컨트롤러만 컨테이너 안
    // localhost에 묶는다(나머지 리스너는 그대로)
    @Container
    static final KafkaContainer KAFKA = new KafkaContainer("apache/kafka:3.9.0") {
        @Override
        protected void configure() {
            super.configure();
            withEnv("KAFKA_LISTENERS", "PLAINTEXT://0.0.0.0:9092,BROKER://0.0.0.0:9093,CONTROLLER://localhost:9094");
        }
    };

    @DynamicPropertySource
    static void kafka(DynamicPropertyRegistry registry) {
        registry.add("spring.kafka.bootstrap-servers", KAFKA::getBootstrapServers);
        registry.add("spring.kafka.consumer.group-id", () -> "common-test");
    }

    @BeforeAll
    static void createTopics() throws Exception {
        try (AdminClient admin = AdminClient.create(Map.of(AdminClientConfig.BOOTSTRAP_SERVERS_CONFIG, KAFKA.getBootstrapServers()))) {
            admin.createTopics(List.of(new NewTopic(ORDER_TOPIC, 3, (short) 1), new NewTopic(LISTENER_TOPIC, 1, (short) 1)))
                    .all().get(30, TimeUnit.SECONDS);
        }
    }

    @Autowired EventPublisher publisher;
    @Autowired ProducerFactory<?, ?> producerFactory;
    @Autowired ConsumerFactory<String, String> consumerFactory;
    @Autowired KafkaListenerEndpointRegistry listenerRegistry;
    @Autowired MeterRegistry meterRegistry;
    @Autowired ListenerConfig.Received received;

    @AfterEach
    void clearMdc() {
        MDC.clear();
    }

    @Test
    void 같은_키의_메시지는_보낸_순서대로_봉투와_추적_ID_헤더를_담아_도착한다() throws Exception {
        MDC.put(RequestIdFilter.MDC_KEY, "req-123");
        for (int i = 1; i <= 5; i++) {
            publisher.publish(ORDER_TOPIC, "job-7", "job.step", 1, Map.of("step", i)).get(10, TimeUnit.SECONDS);
        }

        List<ConsumerRecord<String, String>> records = readAll(ORDER_TOPIC, 5);

        assertThat(records).extracting(ConsumerRecord::key).containsOnly("job-7");
        assertThat(records).extracting(ConsumerRecord::partition).hasSize(5).containsOnly(records.getFirst().partition());
        assertThat(records).extracting(r -> EventJson.read(r.value()).payload().get("step").asInt())
                .containsExactly(1, 2, 3, 4, 5);
        EventEnvelope first = EventJson.read(records.getFirst().value());
        assertThat(first.eventId()).hasSize(36);
        assertThat(first.eventType()).isEqualTo("job.step");
        assertThat(first.eventVersion()).isEqualTo(1);
        assertThat(first.occurredAt()).isNotNull();
        assertThat(first.traceId()).isEqualTo("req-123");
        assertThat(new String(records.getFirst().headers().lastHeader(EventPublisher.TRACE_ID_HEADER).value(), StandardCharsets.UTF_8))
                .isEqualTo("req-123");
    }

    @Test
    void 리스너는_처리하는_동안_보낸_쪽의_추적_ID를_로그_문맥에_둔다() throws Exception {
        MDC.put(RequestIdFilter.MDC_KEY, "req-listen");
        publisher.publish(LISTENER_TOPIC, "k", "job.step", 1, Map.of("x", 1)).get(10, TimeUnit.SECONDS);

        ListenerConfig.Seen seen = received.queue.poll(30, TimeUnit.SECONDS);

        assertThat(seen).isNotNull();
        assertThat(seen.mdcRequestId()).isEqualTo("req-listen");
        assertThat(seen.envelope().traceId()).isEqualTo("req-listen");
    }

    @Test
    void 프로듀서는_멱등이고_리스너는_메시지마다_처리_뒤_커밋한다() {
        Map<String, Object> producerConfig = producerFactory.getConfigurationProperties();
        assertThat(producerConfig).containsEntry(ProducerConfig.ENABLE_IDEMPOTENCE_CONFIG, true)
                .containsEntry(ProducerConfig.ACKS_CONFIG, "all");
        assertThat(consumerFactory.getConfigurationProperties())
                .containsEntry("enable.auto.commit", false)
                .containsEntry("auto.offset.reset", "earliest");
        MessageListenerContainer container = listenerRegistry.getListenerContainer("common-test-listener");
        assertThat(container).isNotNull();
        assertThat(container.getContainerProperties().getAckMode()).isEqualTo(ContainerProperties.AckMode.RECORD);
    }

    @Test
    void 클라이언트_지표에_컨슈머_지연이_있다() throws Exception {
        MDC.put(RequestIdFilter.MDC_KEY, "req-metrics");
        publisher.publish(LISTENER_TOPIC, "k", "job.step", 1, Map.of("x", 2)).get(10, TimeUnit.SECONDS);
        received.queue.poll(30, TimeUnit.SECONDS);

        assertThat(meterRegistry.getMeters()).extracting(m -> m.getId().getName())
                .anyMatch(name -> name.startsWith("kafka.consumer") && name.contains("lag"))
                .anyMatch(name -> name.startsWith("kafka.producer"));
    }

    /** 공통 기본값이 적용된 컨슈머로 토픽을 처음부터 읽는다(테스트마다 새 그룹). */
    private List<ConsumerRecord<String, String>> readAll(String topic, int expected) {
        List<ConsumerRecord<String, String>> all = new ArrayList<>();
        try (Consumer<String, String> consumer = consumerFactory.createConsumer("read-" + System.nanoTime(), null)) {
            consumer.subscribe(List.of(topic));
            long deadline = System.currentTimeMillis() + 30_000;
            while (all.size() < expected && System.currentTimeMillis() < deadline) {
                ConsumerRecords<String, String> polled = consumer.poll(Duration.ofMillis(500));
                polled.forEach(all::add);
            }
        }
        return all;
    }

    /** 서비스의 리스너처럼 Kafka 주소가 있을 때만 켠다. 없으면 리스너가 빈 주소로 연결하려다 기동이 멈춘다. */
    @TestConfiguration
    @ConditionalOnKafka
    static class ListenerConfig {

        record Seen(String mdcRequestId, EventEnvelope envelope) {
        }

        static class Received {
            final BlockingQueue<Seen> queue = new LinkedBlockingQueue<>();

            @KafkaListener(id = "common-test-listener", topics = "telescope.test.listened")
            void onMessage(String value) {
                queue.add(new Seen(MDC.get(RequestIdFilter.MDC_KEY), EventJson.read(value)));
            }
        }

        @Bean
        Received received() {
            return new Received();
        }
    }
}
