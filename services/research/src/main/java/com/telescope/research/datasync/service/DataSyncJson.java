package com.telescope.research.datasync.service;

import com.telescope.research.datasync.dto.DataSyncReport;
import com.telescope.research.datasync.dto.DataSyncWarnings;
import tools.jackson.databind.json.JsonMapper;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

/** 적재 결과에서 문서 경고만 골라 JSONB로 남긴다. 기존 작업 결과에 경고 필드가 없으면 빈 경고로 읽는다. */
final class DataSyncJson {

    private static final JsonMapper MAPPER = JsonMapper.builder().build();

    private DataSyncJson() {
    }

    /**
     * 경고 JSON을 만든다.
     *
     * @param notReadyDocuments 준비되지 않아 판에 넣지 않은 공용 문서(#288)
     * @param keptReason        새 판으로 바꾸지 않고 지금 판을 유지하면 그 이유({@link DataSyncWarnings#KEPT_DOCUMENTS_FAILED},
     *                          {@link DataSyncWarnings#KEPT_UNCHANGED}), 새 판을 켜면 {@code null}
     */
    static String warningsFrom(Map<?, ?> result, List<DataSyncWarnings.NotReadyDocument> notReadyDocuments,
                               String keptReason) {
        Object raw = result.get("failedSteps");
        List<String> failedSteps = List.of();
        if (raw != null) {
            if (!(raw instanceof List<?> steps) || steps.stream().anyMatch(step -> !(step instanceof String))) {
                throw new IllegalArgumentException("문서 적재 실패 단계가 목록이 아닙니다.");
            }
            failedSteps = steps.stream().map(String.class::cast).distinct().toList();
        }
        return MAPPER.writeValueAsString(new DataSyncWarnings(failedSteps,
                count(result.get("rawOnly")), count(result.get("parsePending")), notReadyDocuments, keptReason != null,
                keptReason));
    }

    /**
     * 판의 단계별 입력 지문을 JSON으로 만든다(#487). 없으면 {@code null}(워커가 지문을 아직 돌려주지 않음).
     *
     * @throws IllegalArgumentException 단계 이름·지문이 빈 문자열이 아닌 문자열의 맵이 아닐 때
     */
    static String fingerprintsJson(Object raw) {
        if (raw == null) {
            return null;
        }
        if (!(raw instanceof Map<?, ?> map) || map.isEmpty() || map.entrySet().stream().anyMatch(e ->
                !(e.getKey() instanceof String k) || k.isBlank() || !(e.getValue() instanceof String v) || v.isBlank())) {
            throw new IllegalArgumentException("단계별 입력 지문이 계약과 다릅니다.");
        }
        return MAPPER.writeValueAsString(new TreeMap<>(map));
    }

    /** 저장한 단계별 입력 지문을 읽는다. 없으면 {@code null}. */
    @SuppressWarnings("unchecked")
    static Map<String, String> readFingerprints(String json) {
        return json == null ? null : MAPPER.readValue(json, Map.class);
    }

    /** 받은 공용 문서 목록을 JSON으로 만든다(실행 이력의 추적용 기록). */
    static String documentsJson(List<Map<String, Object>> documents) {
        return MAPPER.writeValueAsString(documents);
    }

    /** 아직 끝나지 않았거나 경고 저장 기능 이전의 실행이면 null. 확인하지 않은 결과를 경고 없음으로 표시하지 않는다. */
    static DataSyncWarnings readWarnings(String json) {
        return json == null ? null : MAPPER.readValue(json, DataSyncWarnings.class);
    }

    /** 적재 결과에서 알림용 요약 JSON을 만든다. 만들지 못하면 {@code null}(진단용이라 결과 저장을 막지 않는다). */
    static String reportJson(Map<?, ?> result) {
        try {
            return MAPPER.writeValueAsString(DataSyncReportBuilder.from(result));
        } catch (RuntimeException e) {
            return null;
        }
    }

    /** 저장한 알림용 요약을 읽는다. 없거나 읽지 못하면 {@code null}. */
    static DataSyncReport readReport(String json) {
        if (json == null) {
            return null;
        }
        try {
            return MAPPER.readValue(json, DataSyncReport.class);
        } catch (RuntimeException e) {
            return null;
        }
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
