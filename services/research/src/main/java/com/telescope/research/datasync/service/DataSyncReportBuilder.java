package com.telescope.research.datasync.service;

import com.telescope.research.datasync.dto.DataSyncReport;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 적재 결과({@code Map})에서 알림용 요약({@link DataSyncReport})을 만든다. 진단용이라 모양이 달라도 예외를 올리지 않고
 * 읽을 수 있는 숫자만 담는다(이 때문에 결과 저장이 되돌려지면 안 된다).
 */
final class DataSyncReportBuilder {

    private static final List<String> PLAIN_COUNTED = List.of("document", "prelim", "disclosure");

    private DataSyncReportBuilder() {
    }

    static DataSyncReport from(Map<?, ?> result) {
        return new DataSyncReport(collected(result.get("collected")), loaded(result.get("loaded")), stages(result.get("stages")),
                timings(result.get("timings")), number(result.get("filings")), number(result.get("replaced")),
                documentTypes(result.get("documentList")));
    }

    private static Map<String, Map<String, Integer>> collected(Object raw) {
        Map<String, Map<String, Integer>> out = new LinkedHashMap<>();
        if (!(raw instanceof Map<?, ?> corps)) {
            return out;
        }
        for (Object corp : corps.values()) {
            if (!(corp instanceof Map<?, ?> c)) {
                continue;
            }
            add(out, "xbrl", "new", c.get("saved"));
            add(out, "xbrl", "existing", c.get("exists"));
            add(out, "xbrl", "missing", c.get("no_xbrl"));
            for (String name : PLAIN_COUNTED) {
                if (c.get(name) instanceof Map<?, ?> sub) {
                    add(out, name, "new", sub.get("saved"));
                    add(out, name, "existing", sub.get("exists"));
                    add(out, name, "missing", sub.get("missing_on_dart"));
                    add(out, name, "pending", sub.get("pending"));
                    add(out, name, "failed", sub.containsKey("list_error") ? 1 : 0);
                }
            }
            if (c.get("ir") instanceof Map<?, ?> ir) {
                int wanted = count(ir.get("wanted"));
                int saved = count(ir.get("saved"));
                int missing = ir.get("missing") instanceof List<?> l ? l.size() : 0;
                add(out, "ir", "new", saved);
                add(out, "ir", "existing", Math.max(0, wanted - saved - missing));
                add(out, "ir", "missing", missing);
                add(out, "ir", "failed", ir.containsKey("error") ? 1 : 0);
            }
            if (c.get("news") instanceof Map<?, ?> news) {
                if (news.get("naver") instanceof Map<?, ?> naver) {
                    add(out, "news", "searched", naver.get("items"));
                }
                if (news.get("pages") instanceof Map<?, ?> pages) {
                    add(out, "news", "new", pages.get("saved"));
                    add(out, "news", "existing", pages.get("exists"));
                    add(out, "news", "failed", pages.get("failed"));
                    add(out, "news", "pending", pages.get("left"));
                }
            }
            if (c.get("market") instanceof Map<?, ?> market) {
                for (Object part : market.values()) {
                    add(out, "market", part instanceof Map<?, ?> p && p.containsKey("error") ? "failed" : "ok", 1);
                }
            }
        }
        return out;
    }

    private static void add(Map<String, Map<String, Integer>> out, String category, String key, Object value) {
        out.computeIfAbsent(category, k -> new LinkedHashMap<>()).merge(key, count(value), Integer::sum);
    }

    private static Map<String, Map<String, Integer>> loaded(Object raw) {
        Map<String, Map<String, Integer>> out = new LinkedHashMap<>();
        if (raw instanceof Map<?, ?> steps) {
            steps.forEach((step, values) -> {
                if (step instanceof String name && values instanceof Map<?, ?> counts) {
                    Map<String, Integer> kept = new LinkedHashMap<>();
                    counts.forEach((k, v) -> {
                        if (k instanceof String key && v instanceof Number n && n.intValue() >= 0) {
                            kept.put(key, n.intValue());
                        }
                    });
                    out.put(name, kept);
                }
            });
        }
        return out;
    }

    private static Map<String, String> stages(Object raw) {
        Map<String, String> out = new LinkedHashMap<>();
        if (raw instanceof Map<?, ?> map) {
            map.forEach((k, v) -> {
                if (k instanceof String key && v instanceof String value) {
                    out.put(key, value);
                }
            });
        }
        return out;
    }

    private static List<DataSyncReport.Step> timings(Object raw) {
        List<DataSyncReport.Step> out = new ArrayList<>();
        if (raw instanceof List<?> items) {
            for (Object item : items) {
                if (item instanceof Map<?, ?> t && t.get("step") instanceof String step && t.get("seconds") instanceof Number s
                        && s.doubleValue() >= 0) {
                    out.add(new DataSyncReport.Step(step, s.doubleValue(), Boolean.TRUE.equals(t.get("skipped"))));
                }
            }
        }
        return out;
    }

    private static Map<String, Integer> documentTypes(Object raw) {
        Map<String, Integer> out = new LinkedHashMap<>();
        if (raw instanceof List<?> items) {
            for (Object item : items) {
                if (item instanceof Map<?, ?> doc) {
                    out.merge(doc.get("docType") instanceof String type && !type.isBlank() ? type : "기타", 1, Integer::sum);
                }
            }
        }
        return out;
    }

    private static Integer number(Object value) {
        return value instanceof Number n && n.intValue() >= 0 ? n.intValue() : null;
    }

    private static int count(Object value) {
        return value instanceof Number n && n.intValue() > 0 ? n.intValue() : 0;
    }
}
