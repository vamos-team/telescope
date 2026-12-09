package com.telescope.research.summary.service;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.JsonNodeFactory;

import java.util.ArrayList;
import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * 정리의 근거로 쓸 수 있는 카드 범위와 그 스냅샷(#630, docs/ai/agent-summary.md 6장 ①·7.3·8.2).
 *
 * <p>범위는 고른 카드와, 그중 비교·차트 카드({@code compare}·{@code chart})가 가리키는 원본 표 카드({@code sources})다.
 * 고른 카드라도 애널리스트 Agent 카드(#657)는 넣지 않는다. 애널리스트 Agent(#657)도 같은 범위 규칙을 쓴다.
 * 고르지 않은 카드는 고른 카드와 이어져 있어도 넣지 않는다. 워커가 돌려준 {@code usedCardIds}·{@code expandedSourceCardIds}를
 * 믿지 않고 research가 실행할 때 고정한 캔버스 상태로 직접 계산한다(#498과 같은 방식).
 */
public final class SummaryScope {

    /** 종류별로 "근거 바뀜"을 견줄 칸(agent-summary.md 8.2). 위치·만든 곳·화면 상태는 싣지 않는다. */
    private static final Map<String, List<String>> EVIDENCE_FIELDS = Map.of(
            "table", List.of("tableId", "rows", "cols", "edits"),
            "doc", List.of("docId"),
            "dash", List.of("panel"),
            "compare", List.of("sources"),
            "chart", List.of("sources"),
            "memo", List.of("text"),
            "summary", List.of("summaryRunId"));

    /** 애널리스트 Agent 카드 종류(canvas.md D33). */
    private static final String ANALYST_VIEW = "analyst_view";

    private SummaryScope() {
    }

    /**
     * @param cards    실행할 때의 캔버스 카드 목록
     * @param selected 사용자가 고른 카드 ID
     * @return 고른 카드 ID(고른 순서)와 고른 비교·차트 카드의 원본 카드 ID
     */
    public static Set<String> cardIds(JsonNode cards, Collection<String> selected) {
        Set<String> ids = new LinkedHashSet<>(selected);
        for (JsonNode card : cards) {
            if (!selected.contains(card.path("id").asString(""))) {
                continue;
            }
            String kind = card.path("kind").asString("");
            // 애널리스트 Agent 카드(#657)는 AI가 쓴 글이라 근거 범위가 아니다(analyst-view.md V8)
            if (ANALYST_VIEW.equalsIgnoreCase(kind)) {
                ids.remove(card.path("id").asString(""));
                continue;
            }
            if ("compare".equalsIgnoreCase(kind) || "chart".equalsIgnoreCase(kind)) {
                for (JsonNode source : card.path("sources")) {
                    if (source.isString()) {
                        ids.add(source.asString());
                    }
                }
            }
        }
        return ids;
    }

    /** 범위 안 문서 카드: 문서 번호({@code docId}) → 그 문서를 담은 카드 ID들. */
    public static Map<String, Set<String>> docCards(JsonNode cards, Set<String> ids) {
        Map<String, Set<String>> out = new LinkedHashMap<>();
        for (JsonNode card : cards) {
            String id = card.path("id").asString("");
            if (ids.contains(id) && "doc".equalsIgnoreCase(card.path("kind").asString("")) && card.path("docId").isString()) {
                out.computeIfAbsent(card.path("docId").asString(), k -> new LinkedHashSet<>()).add(id);
            }
        }
        return out;
    }

    /** 범위 안 카드만 남긴 카드 목록. 근거 ID 확인({@code EvidenceScope})에 넘긴다. */
    public static JsonNode cardsIn(JsonNode cards, Set<String> ids) {
        ArrayNode kept = JsonNodeFactory.instance.arrayNode();
        for (JsonNode card : cards) {
            if (ids.contains(card.path("id").asString(""))) {
                kept.add(card);
            }
        }
        return kept;
    }

    /**
     * 범위 안 카드의 스냅샷({@code evidenceCards}). 범위 순서(고른 순서, 원본 표는 뒤)로 {@code id}, {@code kind},
     * 종류별 칸, 카드 메모({@code memo})를 싣는다. {@code null}과 빈 메모는 싣지 않는다. 캔버스에서 이미 사라진 카드는 없다.
     */
    public static List<Map<String, Object>> evidenceCards(JsonNode cards, Set<String> ids) {
        Map<String, JsonNode> byId = new LinkedHashMap<>();
        cards.forEach(c -> byId.put(c.path("id").asString(""), c));
        List<Map<String, Object>> out = new ArrayList<>();
        for (String id : ids) {
            JsonNode card = byId.get(id);
            if (card == null) {
                continue;
            }
            String kind = card.path("kind").asString("");
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("id", id);
            item.put("kind", kind);
            for (String field : EVIDENCE_FIELDS.getOrDefault(kind, List.of())) {
                Object value = SummaryJson.plain(card.get(field));
                if (value != null) {
                    item.put(field, value);
                }
            }
            String memo = card.path("memo").asString("");
            if (!"memo".equals(kind) && !memo.isBlank()) {
                item.put("memo", memo);
            }
            out.add(item);
        }
        return out;
    }

    /** 양 끝이 모두 범위 안 카드인 연결({@code source}, {@code target}, {@code memo}). 빈 선 메모는 {@code null}이다. */
    public static List<Map<String, Object>> evidenceLinks(JsonNode links, Set<String> ids) {
        List<Map<String, Object>> out = new ArrayList<>();
        for (JsonNode link : links) {
            String source = link.path("source").asString("");
            String target = link.path("target").asString("");
            if (ids.contains(source) && ids.contains(target)) {
                String memo = link.path("memo").asString("");
                Map<String, Object> item = new LinkedHashMap<>();
                item.put("source", source);
                item.put("target", target);
                item.put("memo", memo.isBlank() ? null : memo);
                out.add(item);
            }
        }
        return out;
    }
}
