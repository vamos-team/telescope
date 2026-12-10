package com.telescope.research.report.service;

import tools.jackson.databind.JsonNode;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Collection;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * 캔버스 스냅샷으로 보고서 묶음을 계산한다(#830, docs/ai/agent-report.md 4.1·4.2).
 *
 * <p>카드는 점, 연결({@code links[].source/target})과 비교·차트 카드의 원본({@code sources})은 선이다. 방향은 보지 않는다.
 * 메모가 한 장 이상이고 근거 카드(표·비교·차트·문서·대시보드)도 한 장 이상인 덩어리만 묶음이 된다. 화면이 같은 규칙으로
 * 미리보기를 계산하고, research는 이 결과로 요청을 다시 확인한다. 둘이 다르면 이 결과를 따른다.
 */
public final class ReportBundles {

    /** 묶음 이름 최대 글자 수(말줄임표 제외). */
    static final int NAME_MAX = 40;
    static final String UNNAMED = "제목 없는 묶음";
    private static final Set<String> EVIDENCE_KINDS = Set.of("table", "compare", "chart", "doc", "dash");

    /**
     * 묶음 하나.
     *
     * @param index       묶음 차례(0부터, 첫 메모의 카드 차례 순)
     * @param cardIds     묶음 카드 ID(스냅샷 차례)
     * @param memoCardIds 묶음의 메모 카드 ID(스냅샷 차례)
     * @param name        첫 메모 첫 줄로 만든 이름
     * @param key         {@link #key} 값
     */
    public record Bundle(int index, List<String> cardIds, List<String> memoCardIds, String name, String key) {
    }

    private ReportBundles() {
    }

    /** 스냅샷 카드와 연결로 묶음 목록을 만든다. 스냅샷에 없는 카드를 가리키는 선은 무시한다. */
    public static List<Bundle> of(JsonNode cards, JsonNode links) {
        Map<String, JsonNode> byId = new LinkedHashMap<>();
        for (JsonNode card : cards) {
            String id = card.path("id").asString("");
            if (!id.isEmpty()) {
                byId.putIfAbsent(id, card);
            }
        }
        Map<String, String> parent = new LinkedHashMap<>();
        byId.keySet().forEach(id -> parent.put(id, id));
        for (JsonNode link : links) {
            join(parent, link.path("source").asString(""), link.path("target").asString(""));
        }
        for (JsonNode card : byId.values()) {
            String kind = card.path("kind").asString("");
            if ("compare".equals(kind) || "chart".equals(kind)) {
                for (JsonNode source : card.path("sources")) {
                    if (source.isString()) {
                        join(parent, card.path("id").asString(), source.asString());
                    }
                }
            }
        }

        Map<String, List<String>> groups = new LinkedHashMap<>();
        for (String id : byId.keySet()) {
            groups.computeIfAbsent(root(parent, id), r -> new ArrayList<>()).add(id);
        }
        // 첫 메모의 카드 차례 순으로 묶음을 세운다
        List<List<String>> ordered = new ArrayList<>();
        for (Map.Entry<String, JsonNode> entry : byId.entrySet()) {
            if ("memo".equals(entry.getValue().path("kind").asString(""))) {
                List<String> group = groups.remove(root(parent, entry.getKey()));
                if (group != null && group.stream().anyMatch(id -> EVIDENCE_KINDS.contains(kindOf(byId, id)))) {
                    ordered.add(group);
                }
            }
        }

        List<Bundle> bundles = new ArrayList<>();
        for (List<String> group : ordered) {
            List<String> memos = group.stream().filter(id -> "memo".equals(kindOf(byId, id))).toList();
            String name = name(byId.get(memos.get(0)).path("text").asString(null));
            bundles.add(new Bundle(bundles.size(), List.copyOf(group), memos, name, key(group)));
        }
        return bundles;
    }

    /** 묶음 키: 카드 ID를 정렬해 줄바꿈으로 이은 글의 SHA-256 소문자 16진수. 카드 차례와 상관없다. */
    public static String key(Collection<String> cardIds) {
        String joined = String.join("\n", cardIds.stream().sorted().toList());
        try {
            byte[] hash = MessageDigest.getInstance("SHA-256").digest(joined.getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(hash);
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256을 쓸 수 없습니다.", e);
        }
    }

    /** 묶음 이름: 메모의 비어 있지 않은 첫 줄을 다듬어 40자에서 자르고 "…"를 붙인다. 없으면 "제목 없는 묶음". */
    public static String name(String memoText) {
        String line = memoText == null ? "" : memoText.lines().map(String::strip).filter(l -> !l.isEmpty())
                .findFirst().orElse("");
        if (line.isEmpty()) {
            return UNNAMED;
        }
        if (line.codePointCount(0, line.length()) <= NAME_MAX) {
            return line;
        }
        return line.substring(0, line.offsetByCodePoints(0, NAME_MAX)) + "…";
    }

    private static String kindOf(Map<String, JsonNode> byId, String id) {
        return byId.get(id).path("kind").asString("");
    }

    private static void join(Map<String, String> parent, String a, String b) {
        if (!parent.containsKey(a) || !parent.containsKey(b)) {
            return;
        }
        String ra = root(parent, a);
        String rb = root(parent, b);
        if (!ra.equals(rb)) {
            parent.put(rb, ra);
        }
    }

    private static String root(Map<String, String> parent, String id) {
        String r = id;
        while (!parent.get(r).equals(r)) {
            r = parent.get(r);
        }
        parent.put(id, r);
        return r;
    }
}
