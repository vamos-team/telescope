package com.telescope.research.cardplan.service;

import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import java.time.LocalDate;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/** 카드 구성 결과의 범위 재확인 규칙(#527, docs/backend/card-plan.md 3장). */
class CardPlanCheckTest {

    private static final JsonMapper MAPPER = JsonMapper.builder().build();
    private static final LocalDate AS_OF = LocalDate.of(2026, 3, 31);
    private static final Map<String, LocalDate> DOCS = Map.of("41", LocalDate.of(2026, 2, 5),
            "42", LocalDate.of(2026, 4, 2));

    private static CardPlanCheck.Result check(String json, boolean hasDataVersion) {
        return CardPlanCheck.check(MAPPER.readTree(json), AS_OF, hasDataVersion, DOCS);
    }

    private static JsonNode cards(CardPlanCheck.Result r) {
        return r.plan().get("cards");
    }

    @Test
    void 설계_예시는_그대로_남고_계약에_없는_필드는_지운다() {
        CardPlanCheck.Result r = check("""
                {"cards":[
                  {"key":"p1","kind":"table","tableId":"20260310000123:D310000","rows":[3,5],"cols":[0,1],
                   "reason":"  영업이익이 있는 손익계산서 ","vcol":1},
                  {"key":"p2","kind":"table","tableId":"20250311000456:D310000","rows":[3,5],"cols":[0,1]},
                  {"key":"p3","kind":"compare","sources":["p1","p2"],"reason":"전년 비교","openChart":true},
                  {"key":"p4","kind":"doc","documentId":"41","reason":"해킹 사태 비용을 설명한 IR"},
                  {"key":"p5","kind":"dash","panel":"pl_opm"}],
                 "links":[{"source":"p4","target":"p3","memo":"영업이익 감소 원인"}],
                 "meta":{"warnings":[]}}""", true);

        assertThat(r.dropped()).isZero();
        assertThat(r.warnings()).isEmpty();
        assertThat(cards(r)).extracting(c -> c.get("key").asString()).containsExactly("p1", "p2", "p3", "p4", "p5");
        assertThat(cards(r).get(0).get("reason").asString()).isEqualTo("영업이익이 있는 손익계산서");
        assertThat(cards(r).get(0).has("vcol")).isFalse();
        assertThat(cards(r).get(2).has("openChart")).isFalse();
        assertThat(r.plan().get("links").get(0).get("memo").asString()).isEqualTo("영업이익 감소 원인");
    }

    @Test
    void 판이_없으면_표와_대시보드를_빼고_그_표를_원본으로_하는_비교와_연결도_뺀다() {
        CardPlanCheck.Result r = check("""
                {"cards":[
                  {"key":"p1","kind":"table","tableId":"20260310000123:D310000","rows":[3],"cols":[0]},
                  {"key":"p2","kind":"table","tableId":"20250311000456:D310000","rows":[3],"cols":[0]},
                  {"key":"p3","kind":"compare","sources":["p1","p2"]},
                  {"key":"p4","kind":"doc","documentId":"41"},
                  {"key":"p5","kind":"dash","panel":"pl_opm"}],
                 "links":[{"source":"p4","target":"p3"}]}""", false);

        assertThat(cards(r)).extracting(c -> c.get("key").asString()).containsExactly("p4");
        assertThat(r.plan().get("links")).isEmpty();
        assertThat(r.dropped()).isEqualTo(5);  // 표 2·비교·대시보드·연결
    }

    @Test
    void 표는_접수일이_기준_시점_이후이거나_모양이_틀리면_뺀다() {
        CardPlanCheck.Result r = check("""
                {"cards":[
                  {"key":"ok","kind":"table","tableId":"20260331000001:D310000","rows":[0],"cols":[0]},
                  {"key":"late","kind":"table","tableId":"20260401000001:D310000","rows":[0],"cols":[0]},
                  {"key":"shape","kind":"table","tableId":"SKT_2026Q1_is","rows":[0],"cols":[0]},
                  {"key":"baddate","kind":"table","tableId":"20261332000001:D310000","rows":[0],"cols":[0]},
                  {"key":"norows","kind":"table","tableId":"20260310000123:D310000","rows":[],"cols":[0]},
                  {"key":"neg","kind":"table","tableId":"20260310000123:D310000","rows":[-1],"cols":[0]},
                  {"key":"frac","kind":"table","tableId":"20260310000123:D310000","rows":[1.5],"cols":[0]},
                  {"key":"str","kind":"table","tableId":"20260310000123:D310000","rows":["1"],"cols":[0]}],
                 "links":[]}""", true);

        assertThat(cards(r)).extracting(c -> c.get("key").asString()).containsExactly("ok");
        assertThat(r.dropped()).isEqualTo(7);
    }

    @Test
    void 문서는_허용_문서이고_발행일이_기준_시점_이하일_때만_남고_숫자_번호도_받는다() {
        CardPlanCheck.Result r = check("""
                {"cards":[
                  {"key":"p1","kind":"doc","documentId":41},
                  {"key":"p2","kind":"doc","documentId":"42"},
                  {"key":"p3","kind":"doc","documentId":"99"},
                  {"key":"p4","kind":"doc"}],
                 "links":[]}""", true);

        assertThat(cards(r)).singleElement().satisfies(c -> assertThat(c.get("documentId").asString()).isEqualTo("41"));
        assertThat(r.dropped()).isEqualTo(3);
    }

    @Test
    void 뉴스는_기사_ID_모양이_맞고_발행일이_기준_시점_이하일_때만_남고_발행일은_저장하지_않는다() {
        CardPlanCheck.Result r = check("""
                {"cards":[
                  {"key":"p1","kind":"news","articleId":"2226f8ed482eee86","publishedDate":"2026-03-31","reason":"해킹 보도"},
                  {"key":"p2","kind":"news","articleId":"news:0123456789abcdef","publishedDate":"2026-01-02"},
                  {"key":"p3","kind":"news","articleId":"2226f8ed482eee87","publishedDate":"2026-04-01"},
                  {"key":"p4","kind":"news","articleId":"a1","publishedDate":"2026-01-02"},
                  {"key":"p5","kind":"news","articleId":"2226f8ed482eee88"},
                  {"key":"p6","kind":"news","articleId":"2226f8ed482eee89","publishedDate":"3월 2일"}],
                 "links":[]}""", true);

        assertThat(cards(r)).extracting(c -> c.get("articleId").asString())
                .containsExactly("2226f8ed482eee86", "0123456789abcdef");
        assertThat(cards(r).get(0).has("publishedDate")).isFalse();
        assertThat(cards(r).get(0).get("reason").asString()).isEqualTo("해킹 보도");
        assertThat(r.dropped()).isEqualTo(4);
    }

    @Test
    void 판이_없으면_뉴스도_뺀다() {
        CardPlanCheck.Result r = check("""
                {"cards":[{"key":"p1","kind":"news","articleId":"2226f8ed482eee86","publishedDate":"2026-03-01"}],
                 "links":[]}""", false);

        assertThat(cards(r)).isEmpty();
        assertThat(r.dropped()).isEqualTo(1);
    }

    @Test
    void 대시보드는_MVP_패널만_남는다() {
        CardPlanCheck.Result r = check("""
                {"cards":[{"key":"p1","kind":"dash","panel":"pl_opm"},{"key":"p2","kind":"dash","panel":"opm"},
                          {"key":"p3","kind":"dash","panel":"cf_dps"}],"links":[]}""", true);

        assertThat(cards(r)).extracting(c -> c.get("panel").asString()).containsExactly("pl_opm");
        assertThat(CardPlanCheck.DASH_PANELS).hasSize(39);
    }

    @Test
    void 비교는_남은_표_원본이_2개_이상일_때만_남고_원본은_중복_없이_남은_것만() {
        CardPlanCheck.Result r = check("""
                {"cards":[
                  {"key":"t1","kind":"table","tableId":"20260310000123:D310000","rows":[0],"cols":[0]},
                  {"key":"t2","kind":"table","tableId":"20250311000456:D310000","rows":[0],"cols":[0]},
                  {"key":"late","kind":"table","tableId":"20260501000001:D310000","rows":[0],"cols":[0]},
                  {"key":"d1","kind":"doc","documentId":"41"},
                  {"key":"c1","kind":"compare","sources":["t1","t2","t2","late"]},
                  {"key":"c2","kind":"compare","sources":["t1","late"]},
                  {"key":"c3","kind":"compare","sources":["t1","d1"]}],
                 "links":[]}""", true);

        assertThat(cards(r)).extracting(c -> c.get("key").asString()).containsExactly("t1", "t2", "d1", "c1");
        assertThat(cards(r).get(3).get("sources")).extracting(JsonNode::asString).containsExactly("t1", "t2");
    }

    @Test
    void 연결은_양쪽_카드가_남아야_하고_메모가_틀리면_메모만_지운다() {
        CardPlanCheck.Result r = check("""
                {"cards":[{"key":"a","kind":"doc","documentId":"41"},{"key":"b","kind":"dash","panel":"pl_op"}],
                 "links":[
                   {"source":"a","target":"b","memo":"  이유  "},
                   {"source":"a","target":"b","memo":12},
                   {"source":"a","target":"b","memo":"   "},
                   {"source":"a","target":"b","memo":"%s"},
                   {"source":"a","target":"b"},
                   {"source":"a","target":"a"},
                   {"source":"a","target":"zz"}]}""".formatted("가".repeat(201)), true);

        JsonNode links = r.plan().get("links");
        assertThat(links).hasSize(5);
        assertThat(links.get(0).get("memo").asString()).isEqualTo("이유");
        for (int i = 1; i < 5; i++) {
            assertThat(links.get(i).has("memo")).isFalse();
        }
        assertThat(r.dropped()).isEqualTo(5);  // 메모 3개 지움 + 연결 2개 뺌
    }

    @Test
    void 키가_없거나_겹치거나_모르는_종류면_빼고_틀린_이유는_이유만_지운다() {
        CardPlanCheck.Result r = check("""
                {"cards":[
                  {"key":"p1","kind":"doc","documentId":"41","reason":["x"]},
                  {"key":"p1","kind":"dash","panel":"pl_op"},
                  {"kind":"doc","documentId":"41"},
                  {"key":"n1","kind":"news","id":"news:1"}],
                 "links":[]}""", true);

        assertThat(cards(r)).singleElement().satisfies(c -> {
            assertThat(c.get("kind").asString()).isEqualTo("doc");
            assertThat(c.has("reason")).isFalse();
        });
        assertThat(r.dropped()).isEqualTo(4);
    }

    @Test
    void 모두_빠지면_이유를_더하고_agent_경고는_그대로_둔다() {
        CardPlanCheck.Result r = check("""
                {"cards":[{"key":"p1","kind":"doc","documentId":"99"}],"links":[],
                 "meta":{"warnings":["찾지 못함", " ", 3, "찾지 못함"]}}""", true);

        assertThat(cards(r)).isEmpty();
        assertThat(r.warnings()).containsExactly("찾지 못함", CardPlanCheck.EMPTY_WARNING);
    }

    @Test
    void cards나_links가_목록이_아니면_계약_위반이다() {
        assertThatThrownBy(() -> check("{\"cards\":{},\"links\":[]}", true)).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> check("{\"cards\":[]}", true)).isInstanceOf(IllegalArgumentException.class);
    }
}
