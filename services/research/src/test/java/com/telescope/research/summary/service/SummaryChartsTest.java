package com.telescope.research.summary.service;

import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

import java.time.LocalDate;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Consumer;

import static org.assertj.core.api.Assertions.assertThat;

/** 정리 차트 재확인(#630, agent-summary.md 7.3): 어긋난 차트만 빼고 수를 센다. claimIndexes는 남은 주장으로 다시 매긴다. */
class SummaryChartsTest {

    private static final JsonMapper MAPPER = JsonMapper.builder().build();
    private static final LocalDate AS_OF = LocalDate.of(2026, 3, 31);
    private static final List<Integer> ALL = List.of(0, 1, 2);
    /** 켜진 상장사(회사 표 시드와 같음, #899). */
    private static final Set<String> LISTED = Set.of("SKT", "KT", "LGU+");

    private static Map<String, Object> chart(Consumer<Map<String, Object>> change) {
        Map<String, Object> c = new LinkedHashMap<>(SummaryServiceTest.chart("ch", "SKT", List.of(0), "2026-03-18"));
        change.accept(c);
        return c;
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> spec(Map<String, Object> chart) {
        return (Map<String, Object>) chart.get("spec");
    }

    private static ObjectNode summary(Object charts) {
        Map<String, Object> s = new LinkedHashMap<>();
        s.put("companies", List.of("SKT", "KT"));
        if (charts != null) {
            s.put("charts", charts);
        }
        return (ObjectNode) MAPPER.valueToTree(s);
    }

    private static int kept(Object charts) {
        ObjectNode s = summary(charts);
        SummaryCharts.check(s, ALL, AS_OF, LISTED);
        return s.path("charts").size();
    }

    @Test
    void 프리셋_단위_회사_기간_발행일이_맞는_차트만_남긴다() {
        assertThat(kept(List.of(chart(c -> { })))).isEqualTo(1);
        assertThat(kept(List.of(chart(c -> c.put("args", Map.of("kind", "kpis", "company", "SKT", "unit", "eok")))))).isZero();
        assertThat(kept(List.of(chart(c -> c.put("args", Map.of("kind", "perf_combo", "company", "SKT", "unit", "won")))))).isZero();
        assertThat(kept(List.of(chart(c -> c.put("args", Map.of("kind", "perf_combo", "company", "LGU+", "unit", "eok")))))).isZero(); // 결과 회사 밖
        assertThat(kept(List.of(chart(c -> spec(c).put("labels", List.of("2026Q2")))))).isZero();       // 기준 시점 뒤 기간
        assertThat(kept(List.of(chart(c -> spec(c).put("labels", List.of("2025Q4", "2026-Q2")))))).isZero(); // 읽을 수 없는 기간
        assertThat(kept(List.of(chart(c -> spec(c).put("labels", List.of()))))).isZero();
        assertThat(kept(List.of(chart(c -> spec(c).remove("labels"))))).isZero();
        assertThat(kept(List.of(SummaryServiceTest.chart("ch", "SKT", List.of(0), "2026-04-01"))))     // 기준 시점 뒤 접수
                .isZero();
        assertThat(kept(List.of(chart(c -> c.remove("spec"))))).isZero();
    }

    @Test
    void 값이_없는_점은_발행일을_보지_않는다() {
        Map<String, Object> point = new LinkedHashMap<>();
        point.put("value", null);
        point.put("publishedDate", null);
        assertThat(kept(List.of(chart(c -> spec(c).put("series",
                List.of(Map.of("name", "영업이익", "points", List.of(point)))))))).isEqualTo(1);
    }

    @Test
    void 두_개까지만_남기고_같은_키는_한_번만_남긴다() {
        ObjectNode s = summary(List.of(chart(c -> c.put("key", "a")), chart(c -> c.put("key", "a")),
                chart(c -> c.put("key", "b")), chart(c -> c.put("key", "c"))));
        assertThat(SummaryCharts.check(s, ALL, AS_OF, LISTED)).isEqualTo(2);
        assertThat(s.path("charts")).extracting(c -> c.path("key").asString()).containsExactly("a", "b");
    }

    @Test
    void 빠진_주장을_건너_순번을_다시_매기고_이어진_주장이_모두_빠지면_뺀다() {
        ObjectNode s = summary(List.of(chart(c -> c.put("claimIndexes", List.of(0, 2))),
                chart(c -> { c.put("key", "x"); c.put("claimIndexes", List.of(1)); })));
        // 원래 주장 0·2만 남았다(1이 빠짐)
        assertThat(SummaryCharts.check(s, List.of(0, 2), AS_OF, LISTED)).isEqualTo(1);
        assertThat(s.path("charts")).singleElement()
                .satisfies(c -> assertThat(c.path("claimIndexes").toString()).isEqualTo("[0,1]"));
    }

    @Test
    void 칸이_없으면_빈_목록이고_목록이_아니면_비우고_하나로_센다() {
        ObjectNode none = summary(null);
        assertThat(SummaryCharts.check(none, ALL, AS_OF, LISTED)).isZero();
        assertThat(none.path("charts").isArray()).isTrue();
        ObjectNode broken = summary("차트");
        assertThat(SummaryCharts.check(broken, ALL, AS_OF, LISTED)).isEqualTo(1);
        assertThat(broken.path("charts").size()).isZero();
    }

    @Test
    void 기간_라벨의_끝날을_계산한다() {
        assertThat(SummaryCharts.periodEnd("2025")).isEqualTo(LocalDate.of(2025, 12, 31));
        assertThat(SummaryCharts.periodEnd("2025Q1")).isEqualTo(LocalDate.of(2025, 3, 31));
        assertThat(SummaryCharts.periodEnd("SKT")).isNull();
    }
}
