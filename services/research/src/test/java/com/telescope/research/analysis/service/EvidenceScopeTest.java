package com.telescope.research.analysis.service;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import tools.jackson.databind.json.JsonMapper;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

class EvidenceScopeTest {

    private static final String CARDS = """
            [
              {"id": "t1", "kind": "table", "tableId": "SKT_2026Q1_is", "rows": [3, 5], "cols": [0, 1],
               "edits": {"3,1": 999}},
              {"id": "t2", "kind": "table", "tableId": "20260318000532:D320000", "rows": [1], "cols": [3]},
              {"id": "d1", "kind": "dash", "panel": "kpi"},
              {"id": "c1", "kind": "compare", "sources": ["t1"]},
              {"id": "m1", "kind": "memo", "text": "메모"},
              {"id": "x1", "kind": "doc", "docId": "17"}
            ]""";

    private final EvidenceScope scope = EvidenceScope.of(JsonMapper.builder().build().readTree(CARDS), List.of(41L, 42L));

    @ParameterizedTest
    @ValueSource(strings = {
            "[SKT_2026Q1_is#r3c0]", "SKT_2026Q1_is#r5c1",
            "[SKT_2026Q1_is#r3c1]",                 // 사용자가 고친 셀도 인정
            "[20260318000532:D320000#r1c3]",        // 표 ID에 ':'가 있어도 표 셀로 읽는다
            "[doc:41]", "[doc:42#f2]", " [doc:41] ",
            "[dash:kpi#영업이익@2]"
    })
    void 범위_안의_근거는_인정한다(String cite) {
        assertThat(scope.allows(cite)).isTrue();
    }

    @ParameterizedTest
    @ValueSource(strings = {
            "[SKT_2026Q1_is#r4c0]",          // 카드에 올리지 않은 행
            "[SKT_2026Q1_is#r3c2]",          // 카드에 올리지 않은 열
            "[KT_2026Q1_is#r3c0]",           // 캔버스에 없는 표
            "[doc:17]",                      // 문서 번호(docId)는 근거 ID가 아니다
            "[doc:99]", "[doc:]",
            "[dash:other#영업이익@2]", "[dash:kpi]",
            "[c_01]", "", "[]", "SKT_2026Q1_is#r99999999999c0"
    })
    void 범위_밖이거나_형식이_다른_근거는_인정하지_않는다(String cite) {
        assertThat(scope.allows(cite)).isFalse();
    }

    @Test
    void 근거가_없으면_인정하지_않는다() {
        assertThat(scope.allows(null)).isFalse();
    }
}
