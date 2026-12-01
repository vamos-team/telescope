package com.telescope.common.event;

import tools.jackson.databind.DeserializationFeature;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** 봉투와 JSON 문자열 사이를 바꾼다. 메시지 값은 문자열(JSON)로 주고받고 변환은 여기서만 한다. */
public final class EventJson {

    // 받는 쪽은 모르는 필드를 무시한다(보내는 쪽이 먼저 필드를 더해도 깨지지 않게)
    private static final JsonMapper MAPPER = JsonMapper.builder()
            .disable(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES)
            .build();

    private EventJson() {
    }

    /** 봉투를 JSON 문자열로 바꾼다. */
    public static String write(EventEnvelope envelope) {
        return MAPPER.writeValueAsString(envelope);
    }

    /** JSON 문자열을 봉투로 읽는다. */
    public static EventEnvelope read(String json) {
        return MAPPER.readValue(json, EventEnvelope.class);
    }

    /** 보낼 내용을 봉투의 {@code payload} 모양으로 바꾼다. */
    static JsonNode valueToTree(Object payload) {
        return MAPPER.valueToTree(payload);
    }

    /** 봉투의 {@code payload}를 원하는 형식으로 읽는다. */
    static <T> T treeToValue(JsonNode payload, Class<T> type) {
        return MAPPER.treeToValue(payload, type);
    }
}
