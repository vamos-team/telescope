package com.telescope.common.event;

import tools.jackson.databind.JsonNode;

import java.time.Instant;

/**
 * Kafka로 주고받는 메시지 값(JSON)의 공통 봉투(#213). 레코드 키는 순서를 지킬 대상의 식별자다.
 * 받는 쪽은 모르는 필드를 무시하므로, 필드를 더해도 예전 소비자가 깨지지 않는다.
 *
 * @param eventId      메시지 하나의 고유 번호(UUID). 받는 쪽이 같은 메시지를 두 번 처리하지 않는 데 쓴다
 * @param eventType    무슨 일인지(예: {@code job.requested}). 한 토픽 안에서 메시지 종류를 가른다
 * @param eventVersion {@code payload} 모양의 버전(1부터). 필드를 지우거나 뜻을 바꿀 때만 올린다
 * @param occurredAt   일이 일어난 시각(UTC)
 * @param traceId      보낸 쪽 요청의 추적 ID({@code X-Request-ID}). 받는 쪽 로그에도 같은 값이 남는다
 * @param payload      이벤트 내용
 */
public record EventEnvelope(
        String eventId,
        String eventType,
        int eventVersion,
        Instant occurredAt,
        String traceId,
        JsonNode payload
) {

    /** {@code payload}를 원하는 형식으로 읽는다. 모르는 필드는 무시한다. */
    public <T> T payloadAs(Class<T> type) {
        return EventJson.treeToValue(payload, type);
    }
}
