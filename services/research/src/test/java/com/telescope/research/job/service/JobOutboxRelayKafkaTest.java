package com.telescope.research.job.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.event.EventEnvelope;
import com.telescope.common.event.EventJson;
import com.telescope.common.event.EventPublisher;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.job.entity.Job;
import com.telescope.research.job.entity.JobOutbox;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobOutboxRepository;
import com.telescope.research.job.repository.JobRepository;
import org.apache.kafka.clients.admin.AdminClient;
import org.apache.kafka.clients.admin.AdminClientConfig;
import org.apache.kafka.clients.admin.NewTopic;
import org.apache.kafka.clients.consumer.ConsumerConfig;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.clients.consumer.KafkaConsumer;
import org.apache.kafka.clients.producer.ProducerConfig;
import org.apache.kafka.common.serialization.StringDeserializer;
import org.apache.kafka.common.serialization.StringSerializer;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.context.annotation.Import;
import org.springframework.kafka.core.DefaultKafkaProducerFactory;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.kafka.KafkaContainer;

import java.time.Clock;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.TimeUnit;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * 아웃박스 릴레이가 실제 브로커(인프라와 같은 apache/kafka:3.9.0)로 요청을 보내고, 받는 쪽이 공통 봉투로 읽는지 확인한다(#214).
 * 인프라는 토픽 자동 생성을 꺼 두므로 토픽을 미리 만든다. 프로듀서는 공통 기본값(멱등·acks=all)과 같게 둔다.
 */
@Testcontainers
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class JobOutboxRelayKafkaTest {

    private static final String TOPIC = "telescope.job.card-plan-requested";

    // backend-common KafkaEventIntegrationTest와 같은 이유로 컨트롤러 리스너만 컨테이너 안 localhost에 묶는다
    @Container
    static final KafkaContainer KAFKA = new KafkaContainer("apache/kafka:3.9.0") {
        @Override
        protected void configure() {
            super.configure();
            withEnv("KAFKA_LISTENERS", "PLAINTEXT://0.0.0.0:9092,BROKER://0.0.0.0:9093,CONTROLLER://localhost:9094");
        }
    };

    @Autowired
    JobRepository jobRepository;

    @Autowired
    JobOutboxRepository outboxRepository;

    @Autowired
    PlatformTransactionManager txManager;

    @BeforeAll
    static void createTopic() throws Exception {
        try (AdminClient admin = AdminClient.create(Map.of(AdminClientConfig.BOOTSTRAP_SERVERS_CONFIG, KAFKA.getBootstrapServers()))) {
            admin.createTopics(List.of(new NewTopic(TOPIC, 6, (short) 1))).all().get(30, TimeUnit.SECONDS);
        }
    }

    @AfterEach
    void tearDown() {
        outboxRepository.deleteAll();
        jobRepository.deleteAll();
    }

    @Test
    void 아웃박스_요청을_브로커로_보내고_받는_쪽이_봉투로_읽는다() {
        TransactionTemplate tx = new TransactionTemplate(txManager);
        Long jobId = tx.execute(status -> {
            Job job = jobRepository.save(Job.create(JobType.CARD_PLAN));
            outboxRepository.save(JobOutbox.of(job.getId(), TOPIC, "{\"cardPlanRunId\":\"run-7\",\"prompt\":\"매출\"}"));
            return job.getId();
        });
        DefaultKafkaProducerFactory<String, String> producerFactory = producerFactory();
        try {
            JobOutboxRelay relay = new JobOutboxRelay(outboxRepository, jobRepository,
                    new EventPublisher(new KafkaTemplate<>(producerFactory), Clock.systemUTC()), tx, Clock.systemUTC(),
                    20, Duration.ofSeconds(30));

            int sent = relay.relayOnce();

            assertThat(sent).isEqualTo(1);
            assertThat(outboxRepository.findByJobIdAndTopic(jobId, TOPIC).orElseThrow().getSentAt()).isNotNull();
            ConsumerRecord<String, String> record = consumeOne();
            assertThat(record.key()).isEqualTo(String.valueOf(jobId));
            EventEnvelope envelope = EventJson.read(record.value());
            assertThat(envelope.eventType()).isEqualTo("job.requested");
            assertThat(envelope.eventVersion()).isEqualTo(1);
            assertThat(envelope.payload().get("cardPlanRunId").asString()).isEqualTo("run-7");
            assertThat(envelope.payload().get("prompt").asString()).isEqualTo("매출");
            assertThat(record.headers().lastHeader(EventPublisher.TRACE_ID_HEADER)).isNotNull();
        } finally {
            producerFactory.destroy();
        }
    }

    @Test
    void 브로커_상한을_넘는_요청은_버리고_작업을_실패로_끝낸다() {
        TransactionTemplate tx = new TransactionTemplate(txManager);
        // 프로듀서 기본 상한(max.request.size 1MB)을 넘는 요청. 큰 캔버스 스냅샷이 실린 경우다
        String huge = "{\"cardPlanRunId\":\"run-8\",\"prompt\":\"" + "가".repeat(600_000) + "\"}";
        Long jobId = tx.execute(status -> {
            Job job = jobRepository.save(Job.create(JobType.CARD_PLAN));
            outboxRepository.save(JobOutbox.of(job.getId(), TOPIC, huge));
            return job.getId();
        });
        DefaultKafkaProducerFactory<String, String> producerFactory = producerFactory();
        try {
            JobOutboxRelay relay = new JobOutboxRelay(outboxRepository, jobRepository,
                    new EventPublisher(new KafkaTemplate<>(producerFactory), Clock.systemUTC()), tx, Clock.systemUTC(),
                    20, Duration.ofSeconds(30));

            int sent = relay.relayOnce();

            assertThat(sent).isZero();
            assertThat(outboxRepository.findByJobIdAndTopic(jobId, TOPIC).orElseThrow().getDiscardedAt()).isNotNull();
            Job failed = jobRepository.findById(jobId).orElseThrow();
            assertThat(failed.getStatus()).isEqualTo(JobStatus.FAILED);
            assertThat(failed.getErrorMessage()).isEqualTo(JobOutboxRelay.TOO_LARGE_MESSAGE);
        } finally {
            producerFactory.destroy();
        }
    }

    /** 공통 기본값(멱등·acks=all)과 같은 프로듀서. */
    private static DefaultKafkaProducerFactory<String, String> producerFactory() {
        return new DefaultKafkaProducerFactory<>(Map.of(
                ProducerConfig.BOOTSTRAP_SERVERS_CONFIG, KAFKA.getBootstrapServers(),
                ProducerConfig.ENABLE_IDEMPOTENCE_CONFIG, true,
                ProducerConfig.ACKS_CONFIG, "all",
                ProducerConfig.KEY_SERIALIZER_CLASS_CONFIG, StringSerializer.class,
                ProducerConfig.VALUE_SERIALIZER_CLASS_CONFIG, StringSerializer.class));
    }

    /** 토픽 처음부터 읽어 메시지 하나를 받는다. */
    private static ConsumerRecord<String, String> consumeOne() {
        try (KafkaConsumer<String, String> consumer = new KafkaConsumer<>(Map.of(
                ConsumerConfig.BOOTSTRAP_SERVERS_CONFIG, KAFKA.getBootstrapServers(),
                ConsumerConfig.GROUP_ID_CONFIG, "job-outbox-test",
                ConsumerConfig.AUTO_OFFSET_RESET_CONFIG, "earliest",
                ConsumerConfig.KEY_DESERIALIZER_CLASS_CONFIG, StringDeserializer.class,
                ConsumerConfig.VALUE_DESERIALIZER_CLASS_CONFIG, StringDeserializer.class))) {
            consumer.subscribe(List.of(TOPIC));
            List<ConsumerRecord<String, String>> received = new ArrayList<>();
            long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(30);
            while (received.isEmpty() && System.nanoTime() < deadline) {
                consumer.poll(Duration.ofMillis(500)).forEach(received::add);
            }
            assertThat(received).hasSize(1);
            return received.getFirst();
        }
    }
}
