package com.telescope.research.job.service;

import tools.jackson.databind.json.JsonMapper;

/** 작업에 저장하는 시작 요청과 JSON 문자열 사이를 바꾼다. 엔티티는 JSON을 문자열로 들고 있고 변환은 여기서만 한다. */
final class StartRequestJson {

    private static final JsonMapper MAPPER = JsonMapper.builder().build();

    private StartRequestJson() {
    }

    /** 요청을 JSON 문자열로 바꾼다. */
    static String write(Object request) {
        return MAPPER.writeValueAsString(request);
    }

    /** 저장한 JSON을 요청 형식으로 다시 읽는다. */
    static <T> T read(String json, Class<T> type) {
        return MAPPER.readValue(json, type);
    }
}
