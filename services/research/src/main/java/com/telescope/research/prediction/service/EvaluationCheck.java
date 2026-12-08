package com.telescope.research.prediction.service;

import com.telescope.research.prediction.entity.EvaluationWindow;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.util.HashSet;
import java.util.Set;
import java.util.function.Predicate;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 예측 평가 결과의 근거를 다시 확인한다(#289, ai-contract 2.14 C6·C10·C9, docs/ai/agent-evaluation.md 7.3).
 * agent 결과를 그대로 믿지 않고, 시작할 때 고정한 평가 기간과 평가한 질문 생성 결과로 판단한다.
 *
 * <ul>
 *   <li>{@code target}: 분기·기간·기준 시점을 실행에 고정한 값으로 덮어쓴다</li>
 *   <li>리포트({@code reports[]}): {@code cite}가 자기 {@code nid}의 {@code [report:{nid}]}이고, 발행일이
 *       {@code from ≤ 발행일 ≤ asOfDate}인 것만 남긴다</li>
 *   <li>쟁점({@code issues[]}): 남은 리포트 ID만 남긴다. 자체 평가의 {@code cites}는 남은 리포트 근거이거나 접수일이
 *       기준 시점 이하인 공시 표 셀만 남긴다(문서·대시보드 근거는 발행일을 알 수 없어 뺀다). 출처가 하나도 없으면 쟁점을 뺀다</li>
 *   <li>판정({@code matches[]}): 평가한 질문 ID만 남긴다. 빠진 쟁점을 가리키면 {@code issueId}를 비운다.
 *       {@code verdict}는 {@code issueId}로 다시 정한다(쟁점이 있으면 {@code hit})</li>
 *   <li>놓친 쟁점({@code missed[]}): 남은 쟁점만 남긴다. {@code claims}는 넘긴 주장 ID만 남기고, 비면 {@code no_evidence}</li>
 *   <li>가정 대조({@code checks[]}): 평가한 가정 ID여야 하고, {@code cite}·{@code cites}·{@code actualCite}·{@code actualCites}가
 *       모두 접수일이 기준 시점 이하인 공시 표 셀이어야 한다. 가정 쪽·실적 쪽에 셀이 하나 이상 있어야 한다.
 *       {@code assumptionCite}는 질문 생성 때 확인한 값이라 보지 않는다</li>
 *   <li>리포트·쟁점·판정을 뺐으면 정밀도·재현율을 남은 값으로 다시 계산한다(agent-evaluation.md 4.4)</li>
 * </ul>
 * 목록 자리에 목록이 아닌 값이 오면 빈 목록으로 바꾸고 1로 센다. 총평·이유 글은 근거 ID 단위로 거를 수 없어 고치지 않는다.
 */
final class EvaluationCheck {

    /** 공시 표 셀: 접수번호(앞 8자리가 접수일) + 표 코드 + 행·열. 예: {@code 20260814000321:D310000#r3c0}. */
    private static final Pattern TABLE_CELL = Pattern.compile("^(\\d{8})\\d{6}:[A-Za-z0-9_]+#r\\d+c\\d+$");
    private static final String REPORT_PREFIX = "report:";

    private EvaluationCheck() {
    }

    /**
     * 결과를 제자리에서 고치고 뺀 수를 돌려준다.
     *
     * @param root          ai 결과(객체)
     * @param window        실행에 고정한 평가 기간
     * @param questionIds   평가한 질문 생성 결과의 질문 ID({@code q1}…)
     * @param assumptionIds 같은 결과의 가정 ID({@code a1}…)
     * @param claimIds      질문 생성에 넘긴 주장 ID
     */
    static int check(ObjectNode root, EvaluationWindow window, Set<String> questionIds, Set<String> assumptionIds,
                     Set<String> claimIds) {
        fixTarget(root, window);
        int dropped = 0;

        Set<String> reportIds = new HashSet<>();
        Set<String> reportCites = new HashSet<>();
        ArrayNode reports = list(root, "reports");
        if (reports == null) {
            dropped++;
        } else {
            for (int i = reports.size() - 1; i >= 0; i--) {
                JsonNode r = reports.get(i);
                if (validReport(r, window)) {
                    reportIds.add(r.path("id").asString());
                    reportCites.add(unwrap(r.path("cite").asString()));
                } else {
                    reports.remove(i);
                    dropped++;
                }
            }
        }

        Set<String> issueIds = new HashSet<>();
        ArrayNode issues = list(root, "issues");
        if (issues == null) {
            dropped++;
        } else {
            for (int i = issues.size() - 1; i >= 0; i--) {
                if (!(issues.get(i) instanceof ObjectNode issue) || !nonBlank(issue.get("id"))) {
                    issues.remove(i);
                    dropped++;
                    continue;
                }
                dropped += keep(issue, "reports", reportIds::contains);
                dropped += keep(issue, "cites", c -> reportCites.contains(unwrap(c)) || tableCellOnOrBefore(c, window.asOfDate()));
                if (issue.path("reports").isEmpty() && issue.path("cites").isEmpty()) {
                    issues.remove(i);
                    dropped++;
                } else {
                    issueIds.add(issue.get("id").asString());
                }
            }
        }

        ArrayNode matches = list(root, "matches");
        if (matches == null) {
            dropped++;
        } else {
            for (int i = matches.size() - 1; i >= 0; i--) {
                if (!(matches.get(i) instanceof ObjectNode match) || !questionIds.contains(match.path("questionId").asString(""))) {
                    matches.remove(i);
                    dropped++;
                    continue;
                }
                JsonNode issueId = match.get("issueId");
                if (issueId != null && !issueId.isNull() && !issueIds.contains(issueId.asString(""))) {
                    match.putNull("issueId");
                    dropped++;
                }
                match.put("verdict", match.path("issueId").isNull() || match.path("issueId").isMissingNode() ? "off" : "hit");
            }
        }

        ArrayNode missed = list(root, "missed");
        if (missed == null) {
            dropped++;
        } else {
            for (int i = missed.size() - 1; i >= 0; i--) {
                if (!(missed.get(i) instanceof ObjectNode m) || !issueIds.contains(m.path("issueId").asString(""))) {
                    missed.remove(i);
                    dropped++;
                    continue;
                }
                dropped += keep(m, "claims", claimIds::contains);
                if (m.path("claims").isEmpty()) {
                    m.put("kind", "no_evidence");
                }
            }
        }
        // 여기까지 뺀 것은 쟁점 대조 쪽이다. 하나라도 뺐으면 지표를 남은 값으로 다시 계산한다
        boolean sectionsChanged = dropped > 0;

        ArrayNode checks = list(root, "checks");
        if (checks == null) {
            dropped++;
        } else {
            for (int i = checks.size() - 1; i >= 0; i--) {
                if (!validCheck(checks.get(i), assumptionIds, window.asOfDate())) {
                    checks.remove(i);
                    dropped++;
                }
            }
        }

        if (sectionsChanged) {
            // 목록이 아니어서 빈 배열로 바꾼 쪽도 바뀐 값으로 계산한다
            recomputeMetrics(root, (ArrayNode) root.get("issues"), (ArrayNode) root.get("matches"));
        }
        return dropped;
    }

    /** 실행에 고정한 분기·기간·기준 시점으로 덮어쓴다. {@code label}·{@code company}는 agent 값을 둔다. */
    private static void fixTarget(ObjectNode root, EvaluationWindow window) {
        ObjectNode target = root.get("target") instanceof ObjectNode t ? t : root.putObject("target");
        target.put("quarter", window.quarter());
        target.put("from", window.from().toString());
        target.put("to", window.to().toString());
        target.put("asOfDate", window.asOfDate().toString());
    }

    private static boolean validReport(JsonNode r, EvaluationWindow window) {
        if (!r.isObject() || !nonBlank(r.get("id")) || !(r.path("cite").isString())) {
            return false;
        }
        JsonNode nid = r.get("nid");
        String nidText = nid == null ? "" : nid.isString() ? nid.asString().strip() : nid.isIntegralNumber() ? nid.asString() : "";
        if (nidText.isEmpty() || !unwrap(r.path("cite").asString()).equals(REPORT_PREFIX + nidText)) {
            return false;
        }
        LocalDate published = date(r.get("publishedDate"));
        return published != null && !published.isBefore(window.from()) && !published.isAfter(window.asOfDate());
    }

    private static boolean validCheck(JsonNode c, Set<String> assumptionIds, LocalDate asOfDate) {
        if (!c.isObject() || !assumptionIds.contains(c.path("assumptionId").asString(""))) {
            return false;
        }
        return cellsOk(c, "cite", "cites", asOfDate) && cellsOk(c, "actualCite", "actualCites", asOfDate);
    }

    /**
     * 한쪽(가정 또는 실적)의 셀이 모두 기준 시점 이하 공시 표 셀이고 하나 이상 있는지. 단일 필드는 없거나 {@code null}이어도 되지만
     * 있으면 셀이어야 한다. 목록 필드는 없어도 되지만 있으면 목록이고 모든 원소가 셀이어야 한다.
     */
    private static boolean cellsOk(JsonNode c, String single, String many, LocalDate asOfDate) {
        int cells = 0;
        JsonNode one = c.get(single);
        if (one != null && !one.isNull()) {
            if (!one.isString() || !tableCellOnOrBefore(one.asString(), asOfDate)) {
                return false;
            }
            cells++;
        }
        JsonNode list = c.get(many);
        if (list != null && !list.isNull()) {
            if (!list.isArray()) {
                return false;
            }
            for (JsonNode cell : list) {
                if (!cell.isString() || !tableCellOnOrBefore(cell.asString(), asOfDate)) {
                    return false;
                }
                cells++;
            }
        }
        return cells > 0;
    }

    /**
     * 정밀도 = 쟁점과 짝지은 질문 / 전체 질문, 재현율 = 짝지은 질문이 있는 쟁점 / 전체 쟁점(%, 반올림). 쟁점이 없으면
     * 둘 다, 판정이 없으면 정밀도가 {@code null}이다(agent와 같다).
     */
    private static void recomputeMetrics(ObjectNode root, ArrayNode issues, ArrayNode matches) {
        if (issues.isEmpty()) {
            root.putNull("precision");
            root.putNull("recall");
            return;
        }
        Set<String> hitIssues = new HashSet<>();
        int hits = 0;
        for (JsonNode m : matches) {
            if (m.path("issueId").isString()) {
                hits++;
                hitIssues.add(m.path("issueId").asString());
            }
        }
        // agent(Python round)와 같게 .5는 짝수로 반올림한다
        if (matches.isEmpty()) {
            root.putNull("precision");
        } else {
            root.put("precision", (long) Math.rint(hits * 100.0 / matches.size()));
        }
        root.put("recall", (long) Math.rint(hitIssues.size() * 100.0 / issues.size()));
    }

    /** {@code parent.field}의 문자열 원소 중 조건을 만족하는 것만 남긴다. 목록이 아니면 빈 목록으로 바꾼다. 뺀 수를 돌려준다. */
    private static int keep(ObjectNode parent, String field, Predicate<String> allowed) {
        JsonNode node = parent.get(field);
        if (node == null || node.isNull()) {
            parent.putArray(field);
            return 0;
        }
        if (!(node instanceof ArrayNode array)) {
            parent.putArray(field);
            return 1;
        }
        int dropped = 0;
        for (int i = array.size() - 1; i >= 0; i--) {
            JsonNode v = array.get(i);
            if (!v.isString() || !allowed.test(v.asString())) {
                array.remove(i);
                dropped++;
            }
        }
        return dropped;
    }

    /** {@code root.field}가 목록이면 그 목록, 없으면 빈 목록을 만들어 돌려준다. 목록이 아닌 값이면 빈 목록으로 바꾸고 {@code null}. */
    private static ArrayNode list(ObjectNode root, String field) {
        JsonNode node = root.get(field);
        if (node instanceof ArrayNode array) {
            return array;
        }
        root.putArray(field);
        return node == null || node.isNull() ? (ArrayNode) root.get(field) : null;
    }

    /** 접수일이 기준 시점 이하인 공시 표 셀인지. 앞뒤 대괄호는 있어도 없어도 된다. */
    static boolean tableCellOnOrBefore(String cite, LocalDate asOfDate) {
        Matcher m = TABLE_CELL.matcher(unwrap(cite));
        if (!m.matches()) {
            return false;
        }
        try {
            return !LocalDate.parse(m.group(1), DateTimeFormatter.BASIC_ISO_DATE).isAfter(asOfDate);
        } catch (DateTimeParseException e) {
            return false;
        }
    }

    private static String unwrap(String cite) {
        String id = cite == null ? "" : cite.strip();
        if (id.length() >= 2 && id.startsWith("[") && id.endsWith("]")) {
            id = id.substring(1, id.length() - 1).strip();
        }
        return id;
    }

    private static boolean nonBlank(JsonNode node) {
        return node != null && node.isString() && !node.asString().isBlank();
    }

    private static LocalDate date(JsonNode node) {
        if (node == null || !node.isString()) {
            return null;
        }
        try {
            return LocalDate.parse(node.asString());
        } catch (DateTimeParseException e) {
            return null;
        }
    }
}
