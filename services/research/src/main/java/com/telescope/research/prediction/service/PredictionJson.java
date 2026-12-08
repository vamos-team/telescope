package com.telescope.research.prediction.service;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import java.util.Map;

/**
 * 질문 생성의 JSONB 컬럼(넘긴 주장, 결과)과 자바 값 사이를 바꾼다. 엔티티는 JSON을 문자열로 들고 있고 변환은 여기서만 한다.
 */
final class PredictionJson {

    private static final JsonMapper MAPPER = JsonMapper.builder().build();

    private PredictionJson() {
    }

    /** 값을 JSON 문자열로 바꾼다. */
    static String write(Object value) {
        return MAPPER.writeValueAsString(value);
    }

    /** JSON 문자열을 트리로 읽는다. 비어 있으면 빈 객체. */
    static JsonNode read(String json) {
        if (json == null || json.isBlank()) {
            return MAPPER.createObjectNode();
        }
        return MAPPER.readTree(json);
    }

    /** 자바 값(ai 결과의 Map 등)을 트리로 바꾼다. */
    static JsonNode tree(Object value) {
        return MAPPER.valueToTree(value);
    }

    /** 트리를 자바 값(Map·List 등)으로 바꾼다. 응답에 그대로 싣는 데 쓴다. */
    static Object plain(JsonNode node) {
        return node == null || node.isMissingNode() || node.isNull() ? null : MAPPER.convertValue(node, Object.class);
    }

    /** 객체 트리를 자바 맵으로 바꾼다. 객체가 아니면 {@code null}. */
    @SuppressWarnings("unchecked")
    static Map<String, Object> object(JsonNode node) {
        return node != null && node.isObject() && plain(node) instanceof Map<?, ?> m ? (Map<String, Object>) m : null;
    }
}
