package com.telescope.research.datasync.service;

import com.telescope.research.datasync.dto.DataSyncReport;
import com.telescope.research.datasync.dto.DataSyncRunResponse;
import com.telescope.research.datasync.dto.DataSyncWarnings;
import com.telescope.research.datasync.entity.DataSyncRun;
import com.telescope.research.infra.slack.SlackMessage;
import com.telescope.research.job.entity.JobStatus;

import java.time.Duration;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/** 끝난 적재 실행 하나를 슬랙 글(미리보기 글 + 표가 있는 블록)로 바꾼다. 비밀 값과 파일 경로는 싣지 않는다. */
final class DataSyncReportMessage {

    private static final DateTimeFormatter STARTED_AT = DateTimeFormatter.ofPattern("M월 d일 HH:mm:ss", Locale.KOREAN);
    private static final int ERROR_LIMIT = 300;
    private static final String NONE = "-";
    private static final List<String> DOCUMENT_STEPS = List.of("load.documents", "load.repair", "load.prelim_again",
            "load.documents_again", "load.doc_tables", "load.prelim_documents");
    private static final Map<String, String> STEP_LABELS = new LinkedHashMap<>();

    static {
        STEP_LABELS.put("collect", "수집");
        STEP_LABELS.put("taxonomy", "택소노미");
        STEP_LABELS.put("load", "적재");
        STEP_LABELS.put("load.links", "선");
        STEP_LABELS.put("upload", "업로드");
    }

    private DataSyncReportMessage() {
    }

    /** 새로 시작한 실행 하나를 알리는 글. */
    static SlackMessage started(DataSyncRun run) {
        String origin = run.getRequestedBy() == null ? "예약" : "관리자 직접";
        String mode = run.isForceRebuild() ? "전체 다시 만들기" : "일반";
        String title = "데이터 적재 시작 · 실행 #" + run.getId() + " (" + origin + ")";
        String at = run.getCreatedAt() == null ? NONE : run.getCreatedAt().format(STARTED_AT);
        return new SlackMessage(title + "\n방식: " + mode + "\n시작 시각: " + at,
                List.of(header(title), fields(field("방식", mode), field("시작 시각", at))));
    }

    /**
     * @param run    끝난 실행
     * @param report 저장해 둔 결과 요약. 없으면 표 없이 글만 보낸다
     */
    static SlackMessage format(DataSyncRunResponse run, DataSyncReport report) {
        String title = title(run);
        String origin = run.requestedBy() == null ? "예약" : "관리자 직접";
        Duration took = took(run.startedAt(), run.finishedAt());
        List<Map<String, Object>> blocks = new ArrayList<>();
        blocks.add(header(title + " · 실행 #" + run.id() + " (" + origin + ")"));
        if (run.status() == JobStatus.FAILED) {
            if (took != null) {
                blocks.add(fields(field("소요 시간", duration(took))));
            }
            blocks.add(section("*사유*\n" + truncate(run.errorMessage())));
            return new SlackMessage(plainText(run, report, title, origin, took), blocks);
        }
        blocks.add(fields(summaryFields(run, report, took)));
        if (report != null) {
            List<List<Map<String, Object>>> rows = tableRows(report);
            if (!rows.isEmpty()) {
                blocks.add(table(rows));
            }
            String steps = stepLine(report);
            if (steps != null) {
                blocks.add(context("*단계 시간* " + steps));
            }
        }
        String warnings = warningLines(run.warnings());
        if (warnings != null) {
            blocks.add(section(warnings));
        }
        return new SlackMessage(plainText(run, report, title, origin, took), blocks);
    }

    private static String plainText(DataSyncRunResponse run, DataSyncReport report, String title, String origin, Duration took) {
        List<String> lines = new ArrayList<>();
        lines.add(title + " · 실행 #" + run.id() + " (" + origin + ")");
        if (took != null) {
            lines.add("소요 시간: " + duration(took));
        }
        if (run.status() == JobStatus.FAILED) {
            lines.add("사유: " + truncate(run.errorMessage()));
            return String.join("\n", lines);
        }
        lines.add(versionLine(run));
        if (report != null && report.documentTotal() > 0) {
            lines.add("받은 공용 문서: " + report.documentTotal() + "건");
        }
        String warnings = warningLines(run.warnings());
        if (warnings != null) {
            lines.add(warnings.replace("*", ""));
        }
        return String.join("\n", lines);
    }

    private static String title(DataSyncRunResponse run) {
        if (run.status() == JobStatus.FAILED) {
            return "데이터 적재 실패";
        }
        DataSyncWarnings warnings = run.warnings();
        if (warnings != null && warnings.versionKept()) {
            return DataSyncWarnings.KEPT_UNCHANGED.equals(warnings.keptReason()) ? "데이터 적재 완료: 변경 없음" : "데이터 적재 주의";
        }
        boolean needsCheck = warnings != null
                && (!warnings.failedSteps().isEmpty() || !warnings.notReadyDocuments().isEmpty());
        return needsCheck ? "데이터 적재 완료: 확인 필요" : "데이터 적재 완료";
    }

    private static String versionLine(DataSyncRunResponse run) {
        DataSyncWarnings warnings = run.warnings();
        if (warnings != null && warnings.versionKept()) {
            return DataSyncWarnings.KEPT_UNCHANGED.equals(warnings.keptReason())
                    ? "지금 판 유지: 모든 단계의 입력이 지난 판과 같음"
                    : "지금 판 유지: 공시·IR 적재가 모두 실패";
        }
        return run.dataVersionId() == null ? "새 판: 없음" : "새 판: #" + run.dataVersionId() + (run.active() ? " (활성)" : "");
    }

    private static String versionValue(DataSyncRunResponse run) {
        DataSyncWarnings warnings = run.warnings();
        if (warnings != null && warnings.versionKept()) {
            return "지금 판 유지 (" + (DataSyncWarnings.KEPT_UNCHANGED.equals(warnings.keptReason())
                    ? "모든 단계의 입력이 지난 판과 같음" : "공시·IR 적재가 모두 실패") + ")";
        }
        return run.dataVersionId() == null ? "없음" : "#" + run.dataVersionId() + (run.active() ? " (활성)" : "");
    }

    private static List<Map<String, Object>> summaryFields(DataSyncRunResponse run, DataSyncReport report, Duration took) {
        List<Map<String, Object>> out = new ArrayList<>();
        if (took != null) {
            out.add(field("소요 시간", duration(took)));
        }
        out.add(field("판", versionValue(run)));
        if (report != null) {
            if (report.filings() != null) {
                out.add(field("재무제표 공시", report.filings() + "건"
                        + (report.replaced() != null && report.replaced() > 0 ? " (정정 반영 " + report.replaced() + ")" : "")));
            }
            if (report.documentTotal() > 0) {
                out.add(field("공용 문서", report.documentTotal() + "건"));
            }
        }
        return out;
    }

    private static List<List<Map<String, Object>>> tableRows(DataSyncReport r) {
        List<List<String>> rows = new ArrayList<>();
        row(rows, r, "재무제표(XBRL)", List.of("xbrl"), "financials",
                r.filings() == null ? null : "공시 " + n(r.filings()) + "건", List.of("load.financials"), notes(r, "xbrl", "XBRL 없음"));
        row(rows, r, "잠정실적", List.of("prelim"), "prelim", loadedText(r, "prelim", "filings", "", "건"), List.of("load.prelim"),
                notes(r, "prelim", "DART에 없음"));
        row(rows, r, "수시공시", List.of("disclosure"), "disclosures", loadedText(r, "disclosures", "filings", "", "건"),
                List.of("load.disclosures"), notes(r, "disclosure", "DART에 없음"));
        row(rows, r, "뉴스", List.of("news"), "news", newsLoaded(r), List.of("load.news"), newsNotes(r));
        rows.add(marketRow(r));
        row(rows, r, "정기공시 원문·IR", List.of("document", "ir"), "documents",
                r.documentTotal() > 0 ? "문서 " + n(r.documentTotal()) + "건" : null, DOCUMENT_STEPS,
                join(notes(r, "document", "DART에 없음"), notes(r, "ir", "IR 못 받음")));
        rows.removeIf(row -> row == null);
        if (rows.isEmpty()) {
            return List.of();
        }
        List<List<Map<String, Object>>> out = new ArrayList<>();
        out.add(cells(List.of("종류", "새로 받음", "이미 있음", "적재", "시간", "비고")));
        rows.forEach(row -> out.add(cells(row)));
        return out;
    }

    private static void row(List<List<String>> rows, DataSyncReport r, String label, List<String> categories, String stage,
                            String loaded, List<String> steps, String notes) {
        boolean collected = categories.stream().anyMatch(c -> r.collected().containsKey(c));
        if (!collected && !r.stages().containsKey(stage) && loaded == null) {
            rows.add(null);
            return;
        }
        rows.add(List.of(label, collected ? n(sum(r, categories, "new")) : NONE, collected ? n(sum(r, categories, "existing")) : NONE,
                loadCell(r.stages().get(stage), loaded), time(r, steps), notes == null ? NONE : notes));
    }

    private static List<String> marketRow(DataSyncReport r) {
        boolean collected = r.collected().containsKey("market");
        String loaded = r.loaded("market", "price_rows") == null ? null
                : n(r.loaded("market", "price_rows")) + "행" + (r.loaded("market", "symbols") == null ? ""
                : " (종목 " + r.loaded("market", "symbols") + "개)");
        if (!collected && !r.stages().containsKey("market") && loaded == null) {
            return null;
        }
        Integer failed = r.collected("market", "failed");
        String state = !collected ? NONE : failed != null && failed > 0 ? "일부 실패 " + failed : "수집 성공";
        return List.of("시세", state, NONE, loadCell(r.stages().get("market"), loaded), time(r, List.of("load.market")), NONE);
    }

    private static String newsLoaded(DataSyncReport r) {
        Integer articles = r.loaded("news", "articles");
        if (articles == null) {
            return null;
        }
        Integer body = r.loaded("news", "with_body");
        return "기사 " + n(articles) + "건" + (body == null ? "" : " (본문 " + n(body) + ")");
    }

    private static String newsNotes(DataSyncReport r) {
        List<String> parts = new ArrayList<>();
        Integer searched = r.collected("news", "searched");
        if (searched != null && searched > 0) {
            parts.add("검색 새 기사 " + n(searched));
        }
        Integer failed = r.collected("news", "failed");
        if (failed != null && failed > 0) {
            parts.add("원문 실패 " + n(failed));
        }
        Integer pending = r.collected("news", "pending");
        if (pending != null && pending > 0) {
            parts.add("대기 " + n(pending));
        }
        return parts.isEmpty() ? null : String.join(" · ", parts);
    }

    private static String notes(DataSyncReport r, String category, String missingLabel) {
        List<String> parts = new ArrayList<>();
        Integer missing = r.collected(category, "missing");
        if (missing != null && missing > 0) {
            parts.add(missingLabel + " " + n(missing));
        }
        Integer pending = r.collected(category, "pending");
        if (pending != null && pending > 0) {
            parts.add("대기 " + n(pending));
        }
        Integer failed = r.collected(category, "failed");
        if (failed != null && failed > 0) {
            parts.add("목록 실패 " + n(failed));
        }
        return parts.isEmpty() ? null : String.join(" · ", parts);
    }

    private static String join(String first, String second) {
        if (first == null) {
            return second;
        }
        return second == null ? first : first + " · " + second;
    }

    private static String loadedText(DataSyncReport r, String step, String key, String prefix, String suffix) {
        Integer value = r.loaded(step, key);
        return value == null ? null : prefix + n(value) + suffix;
    }

    private static String loadCell(String stage, String loaded) {
        if ("skipped".equals(stage)) {
            return "건너뜀";
        }
        if ("rebuilt".equals(stage)) {
            return loaded == null ? "재작성" : "재작성 · " + loaded;
        }
        return loaded == null ? NONE : loaded;
    }

    private static int sum(DataSyncReport r, List<String> categories, String key) {
        return categories.stream().mapToInt(c -> r.collected(c, key) == null ? 0 : r.collected(c, key)).sum();
    }

    private static String time(DataSyncReport r, List<String> steps) {
        Double seconds = r.seconds(steps.toArray(String[]::new));
        return seconds == null ? NONE : duration(Duration.ofMillis(Math.round(seconds * 1000)));
    }

    private static String stepLine(DataSyncReport r) {
        List<String> parts = new ArrayList<>();
        STEP_LABELS.forEach((step, label) -> {
            Double seconds = r.seconds(step);
            if (seconds != null) {
                parts.add(label + " " + duration(Duration.ofMillis(Math.round(seconds * 1000))));
            }
        });
        return parts.isEmpty() ? null : String.join(" · ", parts);
    }

    private static String warningLines(DataSyncWarnings warnings) {
        if (warnings == null) {
            return null;
        }
        List<String> lines = new ArrayList<>();
        if (!warnings.failedSteps().isEmpty()) {
            lines.add("*실패한 단계* " + String.join(", ", warnings.failedSteps()));
        }
        if (!warnings.notReadyDocuments().isEmpty()) {
            lines.add("*판에 넣지 못한 문서* " + warnings.notReadyDocuments().size() + "건");
        }
        if (warnings.rawOnly() > 0) {
            lines.add("*원본 글만 넣은 문서* " + warnings.rawOnly() + "건");
        }
        if (warnings.parsePending() > 0) {
            lines.add("*다시 시도 대기* " + warnings.parsePending() + "건");
        }
        return lines.isEmpty() ? null : String.join("\n", lines);
    }

    private static Map<String, Object> header(String text) {
        return Map.of("type", "header", "text", Map.of("type", "plain_text", "text", text));
    }

    private static Map<String, Object> section(String mrkdwn) {
        return Map.of("type", "section", "text", Map.of("type", "mrkdwn", "text", mrkdwn));
    }

    @SafeVarargs
    private static Map<String, Object> fields(Map<String, Object>... fields) {
        return fields(List.of(fields));
    }

    private static Map<String, Object> fields(List<Map<String, Object>> fields) {
        return Map.of("type", "section", "fields", fields);
    }

    private static Map<String, Object> field(String label, String value) {
        return Map.of("type", "mrkdwn", "text", "*" + label + "*\n" + value);
    }

    private static Map<String, Object> context(String mrkdwn) {
        return Map.of("type", "context", "elements", List.of(Map.of("type", "mrkdwn", "text", mrkdwn)));
    }

    private static Map<String, Object> table(List<List<Map<String, Object>>> rows) {
        return Map.of("type", "table", "rows", rows, "column_settings", List.of(
                Map.of("is_wrapped", true), Map.of("align", "right"), Map.of("align", "right"),
                Map.of("is_wrapped", true), Map.of("align", "right"), Map.of("is_wrapped", true)));
    }

    private static List<Map<String, Object>> cells(List<String> texts) {
        return texts.stream().<Map<String, Object>>map(t -> Map.of("type", "raw_text", "text", t)).toList();
    }

    private static String n(int value) {
        return String.format(Locale.ROOT, "%,d", value);
    }

    private static Duration took(LocalDateTime started, LocalDateTime finished) {
        return started == null || finished == null || finished.isBefore(started) ? null : Duration.between(started, finished);
    }

    private static String duration(Duration d) {
        long hours = d.toHours();
        long minutes = d.toMinutesPart();
        long seconds = d.toSecondsPart();
        if (hours > 0) {
            return hours + "시간 " + minutes + "분 " + seconds + "초";
        }
        return minutes > 0 ? minutes + "분 " + seconds + "초" : seconds + "초";
    }

    private static String truncate(String text) {
        if (text == null || text.isBlank()) {
            return "알 수 없음";
        }
        return text.length() <= ERROR_LIMIT ? text : text.substring(0, ERROR_LIMIT) + "…";
    }
}
