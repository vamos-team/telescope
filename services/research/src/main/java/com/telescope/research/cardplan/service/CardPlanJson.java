package com.telescope.research.cardplan.service;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** 카드 구성 실행의 JSON 칸과 값 사이를 바꾼다. 엔티티는 JSON을 문자열로 들고 있고 변환은 여기서만 한다. */
final class CardPlanJson {

    private static final JsonMapper MAPPER = JsonMapper.builder().build();

    private CardPlanJson() {
    }

    /** 값을 JSON 문자열로 바꾼다. */
    static String write(Object value) {
        return MAPPER.writeValueAsString(value);
    }

    /** JSON 문자열을 읽는다. 비어 있으면 빈 객체 노드다. */
    static JsonNode read(String json) {
        if (json == null || json.isBlank()) {
            return MAPPER.createObjectNode();
        }
        return MAPPER.readTree(json);
    }

    /** 값을 JSON 노드로 바꾼다. */
    static JsonNode tree(Object value) {
        return MAPPER.valueToTree(value);
    }

    /** JSON 객체를 고치지 않고 일반 맵으로 바꾼다(네이버 원본 {@code item}을 고르기에 그대로 넘길 때, #759). */
    @SuppressWarnings("unchecked")
    static java.util.Map<String, Object> plainMap(JsonNode node) {
        return MAPPER.convertValue(node, java.util.Map.class);
    }

    /** JSON 노드를 Map·List 같은 평범한 값으로 바꾼다(응답에 그대로 싣기 위해). */
    static Object plain(JsonNode node) {
        return node == null || node.isNull() || node.isMissingNode() ? null : MAPPER.convertValue(node, Object.class);
    }
}
