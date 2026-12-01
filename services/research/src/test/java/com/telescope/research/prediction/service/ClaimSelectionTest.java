package com.telescope.research.prediction.service;

import org.junit.jupiter.api.Test;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

class ClaimSelectionTest {

    private static final List<Map<String, String>> EVIDENCE = List.of(Map.of("cite", "[doc:41]"));

    @Test
    void ID가_있고_판정이_충분이고_근거가_남은_주장만_고른다() {
        Map<String, Object> noId = new HashMap<>(Map.of("verdict", "충분", "evidence", EVIDENCE));
        Map<String, Object> blankId = Map.of("id", " ", "verdict", "충분", "evidence", EVIDENCE);
        Map<String, Object> numberId = Map.of("id", 3, "verdict", "충분", "evidence", EVIDENCE);
        Map<String, Object> ok = Map.of("id", "c1", "verdict", "충분", "evidence", EVIDENCE);
        Map<String, Object> weak = Map.of("id", "c2", "verdict", "보통", "evidence", EVIDENCE);
        Map<String, Object> emptied = Map.of("id", "c3", "verdict", "충분", "evidence", List.of());

        assertThat(ClaimSelection.supportedClaims(Map.of("claims", List.of(noId, blankId, numberId, ok, weak, emptied))))
                .containsExactly(ok);
    }

    @Test
    void 검토_결과가_없거나_주장이_목록이_아니면_빈_목록이다() {
        assertThat(ClaimSelection.supportedClaims(null)).isEmpty();
        assertThat(ClaimSelection.supportedClaims(Map.of("claims", "없음"))).isEmpty();
    }
}
