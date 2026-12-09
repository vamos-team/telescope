package com.telescope.research.summary.service;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** 정리 실행의 JSON 칸과 값 사이를 바꾼다. 엔티티는 JSON을 문자열로 들고 있고 변환은 여기서만 한다. */
public final class SummaryJson {

    private static final JsonMapper MAPPER = JsonMapper.builder().build();

    private SummaryJson() {
    }

    /** 값을 JSON 문자열로 바꾼다. */
    public static String write(Object value) {
        return MAPPER.writeValueAsString(value);
    }

    /** JSON 문자열을 읽는다. 비어 있으면 빈 객체 노드다. */
    public static JsonNode read(String json) {
        if (json == null || json.isBlank()) {
            return MAPPER.createObjectNode();
        }
        return MAPPER.readTree(json);
    }

    /** 값을 JSON 노드로 바꾼다. */
    public static JsonNode tree(Object value) {
        return MAPPER.valueToTree(value);
    }

    /** JSON 노드를 Map·List 같은 평범한 값으로 바꾼다(응답에 그대로 싣기 위해). */
    public static Object plain(JsonNode node) {
        return node == null || node.isNull() || node.isMissingNode() ? null : MAPPER.convertValue(node, Object.class);
    }
}
