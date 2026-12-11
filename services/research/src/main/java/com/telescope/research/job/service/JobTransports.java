package com.telescope.research.job.service;

import com.telescope.common.event.EventPublisher;
import com.telescope.common.event.Topics;
import com.telescope.research.job.entity.JobTransport;
import com.telescope.research.job.entity.JobType;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.stereotype.Component;

import java.util.EnumMap;
import java.util.Map;

/**
 * 작업 종류별 전송 방식과 Kafka 요청 토픽(#214, {@code docs/backend/job-queue.md} Q2·4장).
 *
 * <p>기동할 때 설정을 확인한다. 잘못 두면 요청이 아무 데도 가지 않은 채 쌓이므로 기동을 멈춘다.
 * <ul>
 *   <li>Kafka로 옮길 수 있는 종류는 자료 준비·카드 구성·분석·질문 생성이다. 모두 시작 요청을 저장해 두는 길({@link JobService#queueStartRequest})로
 *       시작하므로, 같은 자리에서 아웃박스에 쓰면 된다. 자료 준비도 이 길로 합쳤다(#861). 데이터 적재는 시작 방식이 다르고
 *       실행 잠금·배포 감지(job-queue.md Q11)를 먼저 정해야 해 뒤 단계에서 옮긴다.</li>
 *   <li>Kafka로 보내는 종류가 있는데 Kafka 주소({@code KAFKA_BOOTSTRAP_SERVERS})가 없으면 릴레이가 없어 요청이 나가지 않는다.</li>
 * </ul>
 */
@Component
@EnableConfigurationProperties(JobTransportProperties.class)
public class JobTransports {

    private static final Map<JobType, String> REQUEST_TOPICS = new EnumMap<>(Map.of(
            JobType.DOCUMENT_PREPARATION, Topics.of("job", "document-preparation-requested"),
            JobType.CARD_PLAN, Topics.of("job", "card-plan-requested"),
            JobType.ANALYSIS, Topics.of("job", "analysis-requested"),
            JobType.PREDICTION, Topics.of("job", "prediction-requested")));

    /** 독 메시지로 끝낸 작업을 job-shell이 실행하지 않도록 알리는 취소 토픽(#805, job-queue.md Q7). 작업 종류와 무관하게 하나다. */
    public static final String CANCEL_TOPIC = Topics.of("job", "cancelled");

    private final JobTransportProperties properties;

    /**
     * @param publisher Kafka 주소가 있을 때만 있는 발행기. 있는지만 본다
     * @throws IllegalStateException 옮길 수 없는 종류를 Kafka로 두었거나, Kafka 주소 없이 Kafka로 두었을 때
     */
    public JobTransports(JobTransportProperties properties, ObjectProvider<EventPublisher> publisher) {
        for (Map.Entry<JobType, JobTransport> entry : properties.transport().entrySet()) {
            if (entry.getValue() == JobTransport.KAFKA && !REQUEST_TOPICS.containsKey(entry.getKey())) {
                throw new IllegalStateException("작업 종류 " + entry.getKey() + "는 아직 Kafka로 보낼 수 없습니다(app.job.transport). "
                        + "Kafka로 보낼 수 있는 종류: " + REQUEST_TOPICS.keySet());
            }
        }
        if (properties.anyKafka() && publisher.getIfAvailable() == null) {
            throw new IllegalStateException("app.job.transport에 kafka로 둔 작업 종류가 있지만 Kafka 주소(KAFKA_BOOTSTRAP_SERVERS)가 없습니다.");
        }
        this.properties = properties;
    }

    /** 이 종류를 Kafka로 보내는지. */
    public boolean usesKafka(JobType jobType) {
        return properties.of(jobType) == JobTransport.KAFKA;
    }

    /**
     * 이 종류의 요청 토픽.
     *
     * @throws IllegalArgumentException Kafka로 보낼 수 없는 종류일 때
     */
    public String requestTopic(JobType jobType) {
        String topic = REQUEST_TOPICS.get(jobType);
        if (topic == null) {
            throw new IllegalArgumentException("Kafka 요청 토픽이 없는 작업 종류: " + jobType);
        }
        return topic;
    }
}
