package com.telescope.research.claim.service;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.JsonNodeFactory;

import java.util.Collection;
import java.util.LinkedHashSet;
import java.util.Set;

/**
 * 주장의 근거로 쓸 수 있는 카드 범위(#498, docs/ai/agent-claim.md 6장 ①·7.3).
 *
 * <p>고른 카드와, 그중 비교 카드({@code compare}, 예전 {@code chart})가 가리키는 원본 표 카드({@code sources})다.
 * 고르지 않은 카드는 고른 카드와 이어져 있어도 넣지 않는다. 워커가 돌려준 {@code usedCardIds}·{@code expandedSourceCardIds}를
 * 그대로 믿지 않고 research가 실행할 때 고정한 캔버스 상태로 직접 계산한다.
 */
final class ClaimScope {

    private ClaimScope() {
    }

    /**
     * @param cards    실행할 때의 캔버스 카드 목록
     * @param selected 사용자가 고른 카드 ID
     * @return 고른 카드 ID와 고른 비교 카드의 원본 카드 ID
     */
    static Set<String> cardIds(JsonNode cards, Collection<String> selected) {
        Set<String> ids = new LinkedHashSet<>(selected);
        for (JsonNode card : cards) {
            if (!selected.contains(card.path("id").asString(""))) {
                continue;
            }
            String kind = card.path("kind").asString("");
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

    /** 범위 안 카드만 남긴 카드 목록. 근거 ID 확인({@code EvidenceScope})에 넘긴다. */
    static JsonNode cardsIn(JsonNode cards, Set<String> ids) {
        ArrayNode kept = JsonNodeFactory.instance.arrayNode();
        for (JsonNode card : cards) {
            if (ids.contains(card.path("id").asString(""))) {
                kept.add(card);
            }
        }
        return kept;
    }
}
