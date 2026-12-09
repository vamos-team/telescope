package com.telescope.research.summary.service;

import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

/** 정리 · 애널리스트 Agent의 근거 범위에서 애널리스트 Agent 카드를 뺀다(#657, analyst-view.md V8). */
class SummaryScopeAnalystViewTest {

    @Test
    void 고른_애널리스트_의견_카드는_근거_범위가_아니다() {
        var cards = SummaryJson.tree(List.of(
                Map.of("id", "t1", "kind", "table"),
                Map.of("id", "c1", "kind", "compare", "sources", List.of("t2")),
                Map.of("id", "t2", "kind", "table"),
                Map.of("id", "av", "kind", "analyst_view")));

        assertThat(SummaryScope.cardIds(cards, List.of("av", "t1", "c1"))).containsExactly("t1", "c1", "t2");
    }
}
