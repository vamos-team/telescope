package com.telescope.research.datasync.service;

import com.telescope.research.datasync.dto.DataSyncWarnings;
import tools.jackson.databind.json.JsonMapper;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;

/** 적재 결과에서 문서 경고만 골라 JSONB로 남긴다. 기존 작업 결과에 경고 필드가 없으면 빈 경고로 읽는다. */
final class DataSyncJson {

    private static final JsonMapper MAPPER = JsonMapper.builder().build();

    private DataSyncJson() {
    }

    /**
     * 경고 JSON을 만든다.
     *
     * @param notReadyDocuments 준비되지 않아 판에 넣지 않은 공용 문서(#288)
     * @param versionKept       새 판으로 바꾸지 않고 지금 판을 유지하는지(#339)
     */
    static String warningsFrom(Map<?, ?> result, List<DataSyncWarnings.NotReadyDocument> notReadyDocuments,
                               boolean versionKept) {
        Object raw = result.get("failedSteps");
        List<String> failedSteps = List.of();
        if (raw != null) {
            if (!(raw instanceof List<?> steps) || steps.stream().anyMatch(step -> !(step instanceof String))) {
                throw new IllegalArgumentException("문서 적재 실패 단계가 목록이 아닙니다.");
            }
            failedSteps = steps.stream().map(String.class::cast).distinct().toList();
        }
        return MAPPER.writeValueAsString(new DataSyncWarnings(failedSteps,
                count(result.get("rawOnly")), count(result.get("parsePending")), notReadyDocuments, versionKept));
    }

    /** 받은 공용 문서 목록을 JSON으로 만든다(실행 이력의 추적용 기록). */
    static String documentsJson(List<Map<String, Object>> documents) {
        return MAPPER.writeValueAsString(documents);
    }

    /** 아직 끝나지 않았거나 경고 저장 기능 이전의 실행이면 null. 확인하지 않은 결과를 경고 없음으로 표시하지 않는다. */
    static DataSyncWarnings readWarnings(String json) {
        return json == null ? null : MAPPER.readValue(json, DataSyncWarnings.class);
    }

    private static int count(Object value) {
        if (value == null) {
            return 0;
        }
        if (!(value instanceof Number number)) {
            throw new IllegalArgumentException("문서 적재 경고 개수가 숫자가 아닙니다.");
        }
        return new BigDecimal(number.toString()).intValueExact();
    }
}
