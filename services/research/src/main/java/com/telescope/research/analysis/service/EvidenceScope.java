package com.telescope.research.analysis.service;

import tools.jackson.databind.JsonNode;

import java.util.ArrayList;
import java.util.Collection;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 한 분석에서 근거로 인정하는 것(ai-contract 2.14 C6·C10, analysis.md A8). 시작할 때 저장한 캔버스 상태와
 * 허용 문서로 만든다. 결과가 올 때의 캔버스가 아니라 분석에 쓴 그 상태로 판단한다.
 *
 * <ul>
 *   <li>문서 {@code doc:{id}}, {@code doc:{id}#f{번호}}: {@code id}가 허용 문서 버전 번호면 인정. {@code #f}는 보지 않는다</li>
 *   <li>대시보드 {@code dash:{panelId}#…@{열}}: 그 패널의 대시보드 카드가 있으면 인정. 행 이름·열은 보지 않는다</li>
 *   <li>표 셀 {@code {tableId}#r{행}c{열}}: {@code tableId}가 같은 표 카드 중 행이 {@code rows}, 열이 {@code cols}에
 *       있는 카드가 있으면 인정. 사용자가 고친 셀({@code edits})도 인정한다</li>
 * </ul>
 * 앞뒤 대괄호는 있어도 없어도 된다. 형식이 맞지 않으면 인정하지 않는다.
 * 질문 생성(#219)도 바탕 분석의 범위로 근거를 확인한다({@link AnalysisEvidenceService#evidenceScope}).
 */
public final class EvidenceScope {

    private static final String DOC = "doc:";
    private static final String DASH = "dash:";
    private static final Pattern TABLE_CELL = Pattern.compile("^(.+)#r(\\d+)c(\\d+)$");

    private final Set<String> documentVersionIds;
    private final Set<String> dashPanels;
    private final Map<String, List<Cells>> tableCards;

    private EvidenceScope(Set<String> documentVersionIds, Set<String> dashPanels, Map<String, List<Cells>> tableCards) {
        this.documentVersionIds = documentVersionIds;
        this.dashPanels = dashPanels;
        this.tableCards = tableCards;
    }

    /**
     * @param cards              분석한 캔버스의 카드 목록(캔버스 열기 응답과 같은 모양)
     * @param documentVersionIds 이 분석에 허용한 문서 버전 번호
     */
    public static EvidenceScope of(JsonNode cards, Collection<Long> documentVersionIds) {
        Set<String> docs = new HashSet<>();
        documentVersionIds.forEach(id -> docs.add(String.valueOf(id)));
        Set<String> panels = new HashSet<>();
        Map<String, List<Cells>> tables = new HashMap<>();
        for (JsonNode card : cards) {
            String kind = card.path("kind").asString("");
            if ("dash".equalsIgnoreCase(kind) && card.path("panel").isString()) {
                panels.add(card.path("panel").asString());
            } else if ("table".equalsIgnoreCase(kind) && card.path("tableId").isString()) {
                tables.computeIfAbsent(card.path("tableId").asString(), k -> new ArrayList<>())
                        .add(new Cells(numbers(card.path("rows")), numbers(card.path("cols"))));
            }
        }
        return new EvidenceScope(docs, panels, tables);
    }

    /** 근거 ID가 이 분석의 범위 안에 있는지. */
    public boolean allows(String cite) {
        if (cite == null) {
            return false;
        }
        String id = unwrap(cite.strip());
        if (id.startsWith(DOC)) {
            String rest = id.substring(DOC.length());
            int hash = rest.indexOf('#');
            return documentVersionIds.contains(hash < 0 ? rest : rest.substring(0, hash));
        }
        if (id.startsWith(DASH)) {
            String rest = id.substring(DASH.length());
            int hash = rest.indexOf('#');
            return hash > 0 && dashPanels.contains(rest.substring(0, hash));
        }
        Matcher m = TABLE_CELL.matcher(id);
        if (!m.matches()) {
            return false;
        }
        int row;
        int col;
        try {
            row = Integer.parseInt(m.group(2));
            col = Integer.parseInt(m.group(3));
        } catch (NumberFormatException e) {
            return false;
        }
        return tableCards.getOrDefault(m.group(1), List.of()).stream().anyMatch(c -> c.contains(row, col));
    }

    private static String unwrap(String cite) {
        if (cite.length() >= 2 && cite.startsWith("[") && cite.endsWith("]")) {
            return cite.substring(1, cite.length() - 1).strip();
        }
        return cite;
    }

    private static Set<Integer> numbers(JsonNode array) {
        Set<Integer> numbers = new HashSet<>();
        for (JsonNode n : array) {
            if (n.isIntegralNumber()) {
                numbers.add(n.asInt());
            }
        }
        return numbers;
    }

    /** 표 카드 하나가 올린 행·열. */
    private record Cells(Set<Integer> rows, Set<Integer> cols) {
        boolean contains(int row, int col) {
            return rows.contains(row) && cols.contains(col);
        }
    }
}
