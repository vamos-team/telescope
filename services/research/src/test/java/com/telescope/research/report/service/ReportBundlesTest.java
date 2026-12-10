package com.telescope.research.report.service;

import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * 보고서 묶음 규칙(#830, docs/ai/agent-report.md 4.1·4.2). ai(test_report_bundles.py)·화면(reportBundle.test.ts)과 같은 경우를 본다.
 */
class ReportBundlesTest {

    private static final JsonMapper JSON = JsonMapper.builder().build();

    private static JsonNode json(String text) {
        return JSON.readTree(text.replace('\'', '"'));
    }

    @Test
    void 주제_둘은_묶음_둘이고_첫_메모_차례를_따른다() {
        JsonNode cards = json("""
                [{'id':'m2','kind':'memo','text':'AIDC 계획\\n둘째'},{'id':'t1','kind':'table'},
                 {'id':'m1','kind':'memo','text':'SKT 영업이익'},{'id':'d1','kind':'doc'}]""");
        JsonNode links = json("[{'source':'m1','target':'t1'},{'source':'d1','target':'m2'}]");

        List<ReportBundles.Bundle> bundles = ReportBundles.of(cards, links);

        assertThat(bundles).extracting(ReportBundles.Bundle::name).containsExactly("AIDC 계획", "SKT 영업이익");
        assertThat(bundles).extracting(ReportBundles.Bundle::index).containsExactly(0, 1);
        assertThat(bundles.get(0).cardIds()).containsExactly("m2", "d1");
        assertThat(bundles.get(1).cardIds()).containsExactly("t1", "m1");
        assertThat(bundles.get(1).key()).isEqualTo(ReportBundles.key(List.of("m1", "t1")));
    }

    @Test
    void 메모와_이어지지_않은_카드는_어느_묶음에도_없다() {
        JsonNode cards = json("[{'id':'m1','kind':'memo','text':'a'},{'id':'t1','kind':'table'},{'id':'t9','kind':'table'}]");
        JsonNode links = json("[{'source':'m1','target':'t1'}]");

        assertThat(ReportBundles.of(cards, links)).singleElement()
                .satisfies(b -> assertThat(b.cardIds()).containsExactly("m1", "t1"));
    }

    @Test
    void 비교_카드의_원본은_선으로_센다() {
        JsonNode cards = json("""
                [{'id':'m1','kind':'memo','text':'a'},{'id':'c1','kind':'compare','sources':['t1','t2','없음']},
                 {'id':'t1','kind':'table'},{'id':'t2','kind':'table'}]""");
        JsonNode links = json("[{'source':'m1','target':'c1'},{'source':'m1','target':'사라진카드'}]");

        assertThat(ReportBundles.of(cards, links)).singleElement()
                .satisfies(b -> assertThat(b.cardIds()).containsExactly("m1", "c1", "t1", "t2"));
    }

    @Test
    void 한_덩어리의_메모_둘은_묶음_하나다() {
        JsonNode cards = json("""
                [{'id':'m1','kind':'memo','text':'첫 메모'},{'id':'t1','kind':'table'},{'id':'m2','kind':'memo','text':'둘째'}]""");
        JsonNode links = json("[{'source':'m1','target':'t1'},{'source':'t1','target':'m2'}]");

        assertThat(ReportBundles.of(cards, links)).singleElement().satisfies(b -> {
            assertThat(b.memoCardIds()).containsExactly("m1", "m2");
            assertThat(b.name()).isEqualTo("첫 메모");
        });
    }

    @Test
    void 메모와_AI_카드만_있으면_묶음이_아니다() {
        JsonNode cards = json("[{'id':'m1','kind':'memo','text':'a'},{'id':'s1','kind':'summary'},{'id':'a1','kind':'analyst_view'}]");
        JsonNode links = json("[{'source':'m1','target':'s1'},{'source':'s1','target':'a1'}]");

        assertThat(ReportBundles.of(cards, links)).isEmpty();
    }

    @Test
    void 이름은_첫_줄을_40자에서_자른다() {
        assertThat(ReportBundles.name("  " + "가".repeat(45) + "\n다음 줄")).isEqualTo("가".repeat(40) + "…");
        assertThat(ReportBundles.name("가".repeat(40))).isEqualTo("가".repeat(40));
        assertThat(ReportBundles.name("\n  \n둘째 줄")).isEqualTo("둘째 줄");
        assertThat(ReportBundles.name("   ")).isEqualTo("제목 없는 묶음");
        assertThat(ReportBundles.name(null)).isEqualTo("제목 없는 묶음");
    }

    @Test
    void 묶음_키는_차례와_상관없는_SHA256이다() {
        // printf 'a\nb' | shasum -a 256
        assertThat(ReportBundles.key(List.of("b", "a")))
                .isEqualTo("7e18f737311b2dc3b2f269dd78396b0351f14fb66efa879f768cb23181883c78");
    }
}
