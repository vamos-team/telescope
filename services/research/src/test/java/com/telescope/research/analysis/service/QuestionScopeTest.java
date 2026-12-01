package com.telescope.research.analysis.service;

import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

class QuestionScopeTest {

    private final QuestionScope scope = QuestionScope.of(List.of(41L), List.of("[SKT_2026Q1_is#r3c1]", "dash:kpi#영업이익@1"));

    @ParameterizedTest
    @ValueSource(strings = {"[doc:41]", "doc:41#f2", "[SKT_2026Q1_is#r3c1]", "SKT_2026Q1_is#r3c1", "[dash:kpi#영업이익@1]"})
    void 허용_문서와_넘긴_주장의_근거는_인정한다(String cite) {
        assertThat(scope.allows(cite)).isTrue();
    }

    @ParameterizedTest
    @ValueSource(strings = {"[doc:99]", "[SKT_2026Q1_is#r5c0]", "[dash:other#x@1]", "[c_01]", ""})
    void 그_밖의_근거는_기준_시점을_확인할_수_없어_인정하지_않는다(String cite) {
        assertThat(scope.allows(cite)).isFalse();
    }
}
