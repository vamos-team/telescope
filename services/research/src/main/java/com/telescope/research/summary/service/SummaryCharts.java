package com.telescope.research.summary.service;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

import java.time.LocalDate;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 정리 결과의 차트({@code summary.charts}) 재확인(#630, docs/ai/agent-summary.md 7.3 "research가 charts[]에 하는 확인").
 *
 * <p>agent가 허용 목록에서 고르고 {@code build_chart}로 계산한 차트를 저장 전에 다시 본다. research는 차트를 다시 계산하지 않는다.
 * 차트 점의 cite는 그 회사 재무제표 셀이라 고른 카드의 행·열과 다를 수 있어 cite 범위로는 보지 않는다. 대신 아래가 어긋나면
 * 그 차트만 뺀다.
 * <ul>
 *   <li>목록이고 {@value #MAX_CHARTS}개 이하(넘는 것부터 뺀다)</li>
 *   <li>{@code args.kind}가 차트 프리셋({@code kpis} 제외), {@code args.unit}이 {@code eok}</li>
 *   <li>{@code args.company}가 켜진 상장사(회사 표, #899)이고, 결과의 회사({@code summary.companies}, 남은 근거의 회사)가 있으면 그 안</li>
 *   <li>{@code spec.labels}가 비지 않은 목록이고, 라벨이 모두 기간 모양({@code 2025}, {@code 2025Q3})이며 기간 끝이 기준 시점 이하</li>
 *   <li>값이 있는 점의 {@code publishedDate}가 있고 기준 시점 이하</li>
 *   <li>{@code claimIndexes}가 남은 주장을 하나 이상 가리킴. 주장을 뺐으면 남은 순번으로 다시 매긴다. 주장이 없는 결과 v2
 *       (#660, #663)는 이 확인을 하지 않는다</li>
 * </ul>
 * 이 칸이 없던 결과(가짜 모드, 예전 실행)도 응답에서 늘 목록이 되게 빈 목록을 넣는다.
 */
final class SummaryCharts {

    static final int MAX_CHARTS = 2;
    /** research 차트 API({@code ChartRequest})와 같은 프리셋에서 {@code kpis}(지표 타일, 차트 아님)를 뺀 것. */
    private static final Set<String> KINDS = Set.of("perf_combo", "margin_lines", "growth_rev_op", "stab_ratios",
            "bs_le", "cf_act", "capex_combo", "peer_opm");
    private static final Pattern PERIOD = Pattern.compile("^(\\d{4})(?:Q([1-4]))?$");

    private SummaryCharts() {
    }

    /**
     * {@code summary.charts}를 다시 확인해 어긋난 차트를 빼고 뺀 수를 돌려준다.
     *
     * @param survivors 남은 주장의 원래 순번(남은 순서대로). 결과 v2(주장 없음)면 {@code null}이고 주장 연결을 보지 않는다
     * @param listed    차트에 쓸 수 있는 회사(켜진 상장사, 회사 표 #899)
     */
    static int check(ObjectNode summary, List<Integer> survivors, LocalDate asOfDate, Set<String> listed) {
        JsonNode node = summary.get("charts");
        ArrayNode kept = summary.arrayNode();
        int dropped = 0;
        if (node instanceof ArrayNode charts) {
            Map<Integer, Integer> remap = new java.util.HashMap<>();
            for (int i = 0; survivors != null && i < survivors.size(); i++) {
                remap.put(survivors.get(i), i);
            }
            Set<String> companies = new HashSet<>();
            summary.path("companies").forEach(c -> companies.add(c.asString("")));
            Set<String> keys = new HashSet<>();
            for (JsonNode chart : charts) {
                if (kept.size() < MAX_CHARTS && chart instanceof ObjectNode c && valid(c, companies, listed, asOfDate)
                        && keys.add(c.path("key").asString("")) && (survivors == null || relink(c, remap))) {
                    kept.add(c);
                } else {
                    dropped++;
                }
            }
        } else if (node != null && !node.isNull()) {
            dropped = 1;  // 목록이 아니면 확인할 수 없어 비운다
        }
        summary.set("charts", kept);
        return dropped;
    }

    private static boolean valid(ObjectNode chart, Set<String> companies, Set<String> listed, LocalDate asOfDate) {
        JsonNode args = chart.path("args");
        String company = args.path("company").asString("");
        if (!KINDS.contains(args.path("kind").asString("")) || !"eok".equals(args.path("unit").asString(""))
                || !listed.contains(company) || (!companies.isEmpty() && !companies.contains(company))) {
            return false;
        }
        JsonNode spec = chart.path("spec");
        if (!spec.isObject() || !spec.path("series").isArray() || !spec.path("labels").isArray()
                || spec.path("labels").isEmpty()) {
            return false;
        }
        // 기간을 읽을 수 없는 라벨(2026-Q2 등)은 기준 시점과 견줄 수 없으므로 그 차트를 뺀다
        for (JsonNode label : spec.path("labels")) {
            LocalDate end = label.isString() ? periodEnd(label.asString()) : null;
            if (end == null || end.isAfter(asOfDate)) {
                return false;
            }
        }
        for (JsonNode series : spec.path("series")) {
            for (JsonNode point : series.path("points")) {
                JsonNode value = point.get("value");
                if (value != null && !value.isNull() && !publishedOnOrBefore(point.get("publishedDate"), asOfDate)) {
                    return false;
                }
            }
        }
        return true;
    }

    /** {@code claimIndexes}를 남은 주장 순번으로 다시 매긴다. 남은 주장을 하나도 가리키지 않으면 {@code false}. */
    private static boolean relink(ObjectNode chart, Map<Integer, Integer> remap) {
        Set<Integer> indexes = new LinkedHashSet<>();
        for (JsonNode i : chart.path("claimIndexes")) {
            if (i.isIntegralNumber() && remap.containsKey(i.asInt())) {
                indexes.add(remap.get(i.asInt()));
            }
        }
        if (indexes.isEmpty()) {
            return false;
        }
        ArrayNode relinked = chart.putArray("claimIndexes");
        new ArrayList<>(indexes).forEach(relinked::add);
        return true;
    }

    /** {@code 2025} → 2025-12-31, {@code 2025Q3} → 2025-09-30. 기간 모양이 아니면 {@code null}. */
    static LocalDate periodEnd(String label) {
        Matcher m = PERIOD.matcher(label);
        if (!m.matches()) {
            return null;
        }
        int quarter = m.group(2) == null ? 4 : Integer.parseInt(m.group(2));
        return LocalDate.of(Integer.parseInt(m.group(1)), quarter * 3, 1).plusMonths(1).minusDays(1);
    }

    private static boolean publishedOnOrBefore(JsonNode publishedDate, LocalDate asOfDate) {
        if (publishedDate == null || !publishedDate.isString()) {
            return false;
        }
        try {
            return !LocalDate.parse(publishedDate.asString()).isAfter(asOfDate);
        } catch (DateTimeParseException e) {
            return false;
        }
    }
}
