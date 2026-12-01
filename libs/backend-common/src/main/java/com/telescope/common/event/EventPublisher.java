package com.telescope.common.event;

import com.telescope.common.web.RequestIdFilter;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.slf4j.MDC;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.kafka.support.SendResult;
import org.springframework.util.StringUtils;

import java.nio.charset.StandardCharsets;
import java.time.Clock;
import java.time.Instant;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;

/**
 * 공통 봉투로 이벤트를 보낸다. Kafka 주소가 설정된 서비스에서만 빈으로 생긴다({@link ConditionalOnKafka}).
 *
 * <p>같은 키의 메시지는 같은 파티션에 들어가 보낸 순서대로 처리된다. 추적 ID는 지금 요청의 것({@code X-Request-ID})을
 * 봉투와 레코드 헤더({@link #TRACE_ID_HEADER})에 함께 싣고, 요청 밖(스케줄러 등)이면 새로 만든다.
 */
public class EventPublisher {

    /** 추적 ID를 싣는 레코드 헤더 이름. 받는 쪽은 이 값을 로그의 {@code requestId}로 쓴다. */
    public static final String TRACE_ID_HEADER = "traceId";

    private final KafkaTemplate<String, String> template;
    private final Clock clock;

    /** 보낼 템플릿과 발생 시각을 정할 시계를 받는다. */
    public EventPublisher(KafkaTemplate<String, String> template, Clock clock) {
        this.template = template;
        this.clock = clock;
    }

    /**
     * 이벤트 하나를 보낸다. 결과는 브로커가 받으면(acks=all) 끝나는 future로 돌려준다.
     *
     * @param topic        {@link Topics} 규약의 토픽
     * @param key          순서를 지킬 대상의 식별자(예: 작업 번호). 비어 있으면 안 된다
     * @param eventType    이벤트 종류
     * @param eventVersion {@code payload} 모양의 버전(1 이상)
     * @param payload      이벤트 내용(JSON으로 바꿀 수 있는 값)
     * @throws IllegalArgumentException 토픽·키·종류·버전이 규약에 맞지 않을 때
     */
    public CompletableFuture<SendResult<String, String>> publish(String topic, String key, String eventType,
                                                                 int eventVersion, Object payload) {
        if (!Topics.isValid(topic)) {
            throw new IllegalArgumentException("토픽 이름은 telescope.<도메인>.<이벤트> 규약을 따라야 합니다: " + topic);
        }
        if (!StringUtils.hasText(key) || !StringUtils.hasText(eventType) || eventVersion < 1) {
            throw new IllegalArgumentException("키와 이벤트 종류는 비어 있을 수 없고 버전은 1 이상이어야 합니다.");
        }
        String traceId = currentTraceId();
        EventEnvelope envelope = new EventEnvelope(UUID.randomUUID().toString(), eventType, eventVersion,
                Instant.now(clock), traceId, EventJson.valueToTree(payload));
        ProducerRecord<String, String> record = new ProducerRecord<>(topic, key, EventJson.write(envelope));
        record.headers().add(TRACE_ID_HEADER, traceId.getBytes(StandardCharsets.UTF_8));
        return template.send(record);
    }

    /** 지금 요청의 추적 ID. 요청 밖이면 새로 만든다. */
    private static String currentTraceId() {
        String id = MDC.get(RequestIdFilter.MDC_KEY);
        return StringUtils.hasText(id) ? id : UUID.randomUUID().toString();
    }
}
