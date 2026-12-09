package com.telescope.research.analysis.service;

import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

/** 분석 요청에서 애널리스트 의견 카드와 그 카드에 닿은 연결을 뺀다(#657, analyst-view.md V8). */
class AnalysisAnalystViewExclusionTest {

    @Test
    void 애널리스트_의견_카드와_닿은_연결을_빼고_나머지는_그대로_둔다() {
        List<Map<String, Object>> cards = List.of(
                Map.of("id", "t1", "kind", "table"),
                Map.of("id", "d1", "kind", "doc"),
                Map.of("id", "av", "kind", "analyst_view", "analystViewRunId", 7, "text", "의견"),
                Map.of("id", "s1", "kind", "summary", "summaryRunId", 3, "text", "정리"));
        List<Map<String, Object>> links = List.of(
                Map.of("id", "l1", "source", "t1", "target", "d1"),
                Map.of("id", "l2", "source", "d1", "target", "av"),
                Map.of("id", "l3", "source", "av", "target", "t1"));

        List<Map<String, Object>> kept = AnalysisService.withoutAnalystViews(cards);

        assertThat(kept).extracting(c -> c.get("id")).containsExactly("t1", "d1", "s1");
        assertThat(AnalysisService.linksAmong(links, kept)).extracting(l -> l.get("id")).containsExactly("l1");
    }
}
