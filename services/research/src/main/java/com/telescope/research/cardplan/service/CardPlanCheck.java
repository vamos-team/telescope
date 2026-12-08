package com.telescope.research.cardplan.service;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 카드 구성 결과의 범위를 다시 확인한다(#527, docs/backend/card-plan.md 3장). agent 결과를 그대로 믿지 않고,
 * 시작할 때 고정한 기준 시점·판·허용 문서로 판단한다. 벗어난 카드와 그 카드에 닿는 연결은 빼고, 모양이 틀린
 * {@code memo}·{@code reason}은 그 값만 지운다. 계약에 없는 필드는 남기지 않는다.
 *
 * <p>표의 행·열이 실제 표 범위 안인지는 보지 않는다(P12, 화면이 올릴 때 확인).
 */
public final class CardPlanCheck {

    /** 재확인 뒤 카드가 하나도 남지 않을 때 더하는 안내(P10). */
    public static final String EMPTY_WARNING = "기준 시점·범위 안의 자료를 찾지 못했습니다.";
    /** {@code memo}·{@code reason} 최대 길이(card-plan.md 3장). */
    static final int TEXT_MAX = 200;

    /** 공시 표 ID: 접수번호(앞 8자리가 접수일) + 표 코드. 예: {@code 20260310000123:D310000}. */
    private static final Pattern TABLE_ID = Pattern.compile("^(\\d{8})\\d{6}:[A-Za-z0-9_]+$");
    private static final DateTimeFormatter BASIC_DATE = DateTimeFormatter.BASIC_ISO_DATE;
    /** 뉴스 기사 ID: 적재가 만드는 sha256 앞 16자(ingestion-worker {@code parsers/news.py}). */
    private static final Pattern ARTICLE_ID = Pattern.compile("^[0-9a-f]{16}$");
    private static final String NEWS_PREFIX = "news:";

    /**
     * MVP 대시보드 패널 39개(docs/frontend/canvas-cards.md D30). 화면이 그릴 수 있는 패널만 남긴다.
     * 패널을 더하거나 빼면 이 목록도 함께 고친다.
     */
    static final Set<String> DASH_PANELS = Set.of(
            "kpis", "op_bridge", "peer_scatter", "cash_bridge", "capex_ratio", "yoy_heat",
            "pl_rev", "pl_op", "pl_opm", "pl_opex_mix", "pl_opex_tree", "pl_table",
            "plq_rev", "plq_op", "plq_opm", "plq_sep",
            "bs_le", "bs_dr", "bs_cur", "bs_assets", "bs_sep_dr", "bs_table",
            "cf_act", "cf_fcf", "cf_cash", "cf_table",
            "cx_stack", "capex", "cx_cum", "cx_dep3", "cx_table",
            "opi", "peer_rev_idx", "peer_opm", "peer_dr", "peer_capex", "peer",
            "ins_op", "ins_capex");

    private static final JsonMapper MAPPER = JsonMapper.builder().build();

    private CardPlanCheck() {
    }

    /**
     * 재확인 결과.
     *
     * @param plan     남은 배치안 {@code { cards, links }}
     * @param warnings 사용자에게 보일 안내(agent 경고 + 빈 배치안 이유)
     * @param dropped  뺀 카드·연결과 지운 {@code memo}·{@code reason} 수
     */
    public record Result(ObjectNode plan, List<String> warnings, int dropped) {
    }

    /**
     * 결과를 다시 확인한다.
     *
     * @param result           job-shell 결과({@code cards}, {@code links}, {@code meta})
     * @param asOfDate         기준 시점
     * @param hasDataVersion   활성 판이 있었는지. 없으면 표·대시보드·뉴스 카드를 뺀다
     * @param allowedDocuments 허용 문서 번호({@code documentId}) → 발행일
     * @throws IllegalArgumentException {@code cards}·{@code links}가 목록이 아닐 때(계약 위반, 작업 실패로 둔다)
     */
    public static Result check(JsonNode result, LocalDate asOfDate, boolean hasDataVersion,
                               Map<String, LocalDate> allowedDocuments) {
        if (!(result.get("cards") instanceof ArrayNode cards) || !(result.get("links") instanceof ArrayNode links)) {
            throw new IllegalArgumentException("카드 구성 결과의 cards·links가 목록이 아닙니다.");
        }
        int[] dropped = {0};
        Set<String> seen = new HashSet<>();
        Set<String> tableKeys = new HashSet<>();
        Map<String, ObjectNode> kept = new HashMap<>();
        List<JsonNode> compares = new ArrayList<>();
        for (JsonNode card : cards) {
            String key = text(card.get("key"));
            if (key == null || !seen.add(key)) {
                dropped[0]++;
                continue;
            }
            String kind = text(card.get("kind"));
            ObjectNode out = null;
            if ("compare".equals(kind)) {
                compares.add(card);
                continue;
            } else if ("table".equals(kind) && hasDataVersion) {
                out = table(card, key, asOfDate);
                if (out != null) {
                    tableKeys.add(key);
                }
            } else if ("doc".equals(kind)) {
                out = doc(card, key, asOfDate, allowedDocuments);
            } else if ("news".equals(kind) && hasDataVersion) {
                out = news(card, key, asOfDate);
            } else if ("dash".equals(kind) && hasDataVersion) {
                String panel = text(card.get("panel"));
                if (panel != null && DASH_PANELS.contains(panel)) {
                    out = base(key, kind);
                    out.put("panel", panel);
                }
            }
            if (out == null) {
                dropped[0]++;
                continue;
            }
            copyText(card, out, "reason", dropped);
            kept.put(key, out);
        }
        for (JsonNode card : compares) {
            Set<String> sources = new LinkedHashSet<>();
            if (card.get("sources") instanceof ArrayNode list) {
                list.forEach(s -> {
                    String source = text(s);
                    if (source != null && tableKeys.contains(source)) {
                        sources.add(source);
                    }
                });
            }
            if (sources.size() < 2) {
                dropped[0]++;
                continue;
            }
            String key = text(card.get("key"));
            ObjectNode out = base(key, "compare");
            ArrayNode sourceNodes = out.putArray("sources");
            sources.forEach(sourceNodes::add);
            copyText(card, out, "reason", dropped);
            kept.put(key, out);
        }

        Set<String> keptKeys = Set.copyOf(kept.keySet());
        ObjectNode plan = MAPPER.createObjectNode();
        ArrayNode cardsOut = plan.putArray("cards");
        // agent가 준 순서를 그대로 둔다(비교 카드를 나중에 확인했어도 자리는 원래대로). 같은 키는 처음 것만 남았다
        for (JsonNode card : cards) {
            ObjectNode out = kept.remove(text(card.get("key")));
            if (out != null) {
                cardsOut.add(out);
            }
        }
        ArrayNode linksOut = plan.putArray("links");
        for (JsonNode link : links) {
            String source = text(link.get("source"));
            String target = text(link.get("target"));
            if (source == null || target == null || source.equals(target)
                    || !keptKeys.contains(source) || !keptKeys.contains(target)) {
                dropped[0]++;
                continue;
            }
            ObjectNode out = MAPPER.createObjectNode();
            out.put("source", source);
            out.put("target", target);
            copyText(link, out, "memo", dropped);
            linksOut.add(out);
        }

        List<String> warnings = new ArrayList<>();
        result.path("meta").path("warnings").forEach(w -> {
            if (w.isString() && !w.asString().isBlank()) {
                warnings.add(w.asString().strip());
            }
        });
        if (cardsOut.isEmpty() && !warnings.contains(EMPTY_WARNING)) {
            warnings.add(EMPTY_WARNING);
        }
        return new Result(plan, List.copyOf(new LinkedHashSet<>(warnings)), dropped[0]);
    }

    /** 표 카드: 모양이 맞고 접수일이 기준 시점 이하이며 행·열이 비지 않은 0 이상 정수일 때만 남긴다. */
    private static ObjectNode table(JsonNode card, String key, LocalDate asOfDate) {
        String tableId = text(card.get("tableId"));
        if (tableId == null) {
            return null;
        }
        Matcher m = TABLE_ID.matcher(tableId);
        if (!m.matches()) {
            return null;
        }
        LocalDate received;
        try {
            received = LocalDate.parse(m.group(1), BASIC_DATE);
        } catch (DateTimeParseException e) {
            return null;
        }
        List<Integer> rows = indexes(card.get("rows"));
        List<Integer> cols = indexes(card.get("cols"));
        if (received.isAfter(asOfDate) || rows == null || cols == null) {
            return null;
        }
        ObjectNode out = base(key, "table");
        out.put("tableId", tableId);
        rows.forEach(out.putArray("rows")::add);
        cols.forEach(out.putArray("cols")::add);
        return out;
    }

    /** 문서 카드: 허용 문서이고 발행일이 기준 시점 이하일 때만 남긴다. 번호는 문자열로 맞춘다. */
    private static ObjectNode doc(JsonNode card, String key, LocalDate asOfDate, Map<String, LocalDate> allowed) {
        JsonNode raw = card.get("documentId");
        String documentId = raw != null && raw.isIntegralNumber() ? raw.asString() : text(raw);
        LocalDate published = documentId == null ? null : allowed.get(documentId);
        if (published == null || published.isAfter(asOfDate)) {
            return null;
        }
        ObjectNode out = base(key, "doc");
        out.put("documentId", documentId);
        return out;
    }

    /**
     * 뉴스 카드(#611): 기사 ID가 적재 모양(16자리 16진수)이고 발행일({@code publishedDate})이 기준 시점 이하일 때만
     * 남긴다. 발행일은 확인에만 쓰고 저장하지 않는다. {@code news:} 앞머리가 붙어 와도 뗀다.
     */
    private static ObjectNode news(JsonNode card, String key, LocalDate asOfDate) {
        String articleId = text(card.get("articleId"));
        String published = text(card.get("publishedDate"));
        if (articleId == null || published == null) {
            return null;
        }
        if (articleId.startsWith(NEWS_PREFIX)) {
            articleId = articleId.substring(NEWS_PREFIX.length());
        }
        LocalDate date;
        try {
            date = LocalDate.parse(published);
        } catch (DateTimeParseException e) {
            return null;
        }
        if (!ARTICLE_ID.matcher(articleId).matches() || date.isAfter(asOfDate)) {
            return null;
        }
        ObjectNode out = base(key, "news");
        out.put("articleId", articleId);
        return out;
    }

    /** 비지 않은 0 이상 정수 목록(중복 제거, 순서 유지). 아니면 {@code null}. */
    private static List<Integer> indexes(JsonNode node) {
        if (!(node instanceof ArrayNode list) || list.isEmpty()) {
            return null;
        }
        Set<Integer> out = new LinkedHashSet<>();
        for (JsonNode n : list) {
            if (!n.isIntegralNumber() || !n.canConvertToInt() || n.asInt() < 0) {
                return null;
            }
            out.add(n.asInt());
        }
        return List.copyOf(out);
    }

    /** 선택 글 칸({@code memo}·{@code reason})을 옮긴다. 있는데 1~200자 문자열이 아니면 지우고 하나 센다. */
    private static void copyText(JsonNode from, ObjectNode to, String field, int[] dropped) {
        JsonNode value = from.get(field);
        if (value == null || value.isNull()) {
            return;
        }
        String s = value.isString() ? value.asString().strip() : null;
        if (s == null || s.isEmpty() || s.length() > TEXT_MAX) {
            dropped[0]++;
            return;
        }
        to.put(field, s);
    }

    private static ObjectNode base(String key, String kind) {
        ObjectNode out = MAPPER.createObjectNode();
        out.put("key", key);
        out.put("kind", kind);
        return out;
    }

    /** 비지 않은 문자열이면 앞뒤 공백을 지워 돌려주고, 아니면 {@code null}. */
    private static String text(JsonNode node) {
        if (node == null || !node.isString()) {
            return null;
        }
        String s = node.asString().strip();
        return s.isEmpty() ? null : s;
    }
}
