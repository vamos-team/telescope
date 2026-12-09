package com.telescope.research.analystview.service;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

import java.time.LocalDate;
import java.time.format.DateTimeParseException;
import java.util.Map;
import java.util.Set;

/**
 * 애널리스트 Agent 결과의 공통 확인(#663 캔버스, #669 둘러보기 연간). 두 결과는 투자의견·목표가 방향·현재 주가·아젠다·근거 유형
 * 칸이 같아 같은 규칙으로 본다(ai-contract 2.19·2.20). 근거(cite) 범위는 실행마다 달라 각 결과 처리가 따로 본다.
 */
public final class AnalystResultChecks {

    static final Set<String> OPINION_LABELS = Set.of("BUY", "HOLD", "SELL");
    static final Set<String> DIRECTION_LABELS = Set.of("UP", "KEEP", "DOWN");
    public static final int AGENDA_MAX = 8;
    public static final int EVIDENCE_TYPES_MAX = 3;
    public static final String PRICE_AFTER_AS_OF_WARNING = "현재 주가 기준일이 기준 시점 뒤라 현재 주가를 뺐습니다.";

    private AnalystResultChecks() {
    }

    /**
     * 결과의 핵심 칸(버전 1, 회사, 투자의견·목표가 방향 라벨과 확률)이 계약 모양인지. 아니면 저장하지 않는다(analyst-view.md V7).
     *
     * @param what 오류 문구에 쓸 결과 이름
     * @throws IllegalStateException 계약과 다를 때
     */
    public static void requireCore(ObjectNode root, String company, String what, Long jobId) {
        JsonNode version = root.get("schemaVersion");
        if (version == null || !version.isIntegralNumber() || version.asInt() != 1) {
            throw new IllegalStateException(what + " 결과의 schemaVersion이 1이 아닙니다: jobId=" + jobId);
        }
        if (!company.equals(text(root.get("company")))) {
            throw new IllegalStateException(what + " 결과의 회사가 요청과 다릅니다: jobId=" + jobId);
        }
        requireLabeled(root.get("opinion"), OPINION_LABELS, "opinion", what, jobId);
        requireLabeled(root.get("targetDirection"), DIRECTION_LABELS, "targetDirection", what, jobId);
    }

    /** {@code {label, probs}}: 라벨은 정해진 값, 확률은 정해진 키에 0~1 숫자. */
    private static void requireLabeled(JsonNode node, Set<String> labels, String field, String what, Long jobId) {
        if (!(node instanceof ObjectNode obj) || !labels.contains(text(obj.get("label")))) {
            throw new IllegalStateException(what + " 결과의 " + field + " 라벨이 계약과 다릅니다: jobId=" + jobId);
        }
        JsonNode probs = obj.get("probs");
        if (probs == null || probs.isNull()) {
            return;
        }
        if (!(probs instanceof ObjectNode p)) {
            throw new IllegalStateException(what + " 결과의 " + field + " 확률이 객체가 아닙니다: jobId=" + jobId);
        }
        for (Map.Entry<String, JsonNode> e : p.properties()) {
            JsonNode v = e.getValue();
            if (!labels.contains(e.getKey()) || !v.isNumber() || v.asDouble() < 0 || v.asDouble() > 1) {
                throw new IllegalStateException(what + " 결과의 " + field + " 확률이 계약과 다릅니다: jobId=" + jobId);
            }
        }
    }

    /** 현재 주가가 없거나 값·기준일이 맞지 않으면 비우고, 비웠으면 경고를 남긴다. */
    public static void checkCurrentPrice(ObjectNode root, ObjectNode meta, LocalDate asOfDate) {
        JsonNode price = root.get("currentPrice");
        if (price == null || price.isNull()) {
            root.putNull("currentPrice");
            return;
        }
        boolean ok = price instanceof ObjectNode p && p.path("value").isNumber() && p.path("value").asDouble() > 0
                && onOrBefore(p.get("date"), asOfDate);
        if (!ok) {
            root.putNull("currentPrice");
            ArrayNode warnings = meta.get("warnings") instanceof ArrayNode w ? w : meta.putArray("warnings");
            warnings.add(PRICE_AFTER_AS_OF_WARNING);
        }
    }

    /** 목록 칸을 앞에서부터 {@code max}개로 줄인다. 목록이 아니면 빈 목록으로 둔다. */
    public static void limit(ObjectNode root, String field, int max) {
        if (!(root.get(field) instanceof ArrayNode items)) {
            root.putArray(field);
            return;
        }
        while (items.size() > max) {
            items.remove(items.size() - 1);
        }
    }

    /** 날짜가 있고 기준 시점 이하인지. 형식이 틀리면 없는 것으로 본다. */
    public static boolean onOrBefore(JsonNode date, LocalDate asOfDate) {
        String value = text(date);
        if (value == null) {
            return false;
        }
        try {
            return !LocalDate.parse(value).isAfter(asOfDate);
        } catch (DateTimeParseException e) {
            return false;
        }
    }

    /** 문자열 노드면 그 값, 아니면 {@code null}. */
    public static String text(JsonNode node) {
        return node != null && node.isString() ? node.asString() : null;
    }
}
