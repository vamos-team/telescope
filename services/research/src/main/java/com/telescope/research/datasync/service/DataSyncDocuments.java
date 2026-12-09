package com.telescope.research.datasync.service;

import com.telescope.research.datasync.dto.DataSyncWarnings.NotReadyDocument;
import com.telescope.research.document.dto.PublicDocument;

import java.time.LocalDate;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

/**
 * 적재 결과의 공용 문서 목록({@code embed}, {@code documentList})을 읽는다(#288·#325, 계약은 {@code docs/ai/document-loading.md} 5.4).
 *
 * <p>준비된({@code ready=true}) 문서만 판에 넣고, 나머지는 문서 키·사유 코드를 경고로 남긴다. 받은 목록 전체(원본·문서 JSON
 * 위치 포함)는 실행 이력에 추적용으로 남긴다. 계약이 어긋나면 예외를 던져 결과를 저장하지
 * 않는다(다음 확인에서 재시도, 한도에 닿으면 실패). 이전 적재기처럼 목록이 없으면 빈 목록이다.
 *
 * @param embed    판의 임베딩 모델 {@code 모델@커밋}. 없으면 {@code null}
 * @param ready    판에 넣을 공용 문서
 * @param notReady 준비되지 않아 넣지 않은 문서
 * @param history  실행 이력에 남길 받은 목록 전체(정해진 필드만)
 */
record DataSyncDocuments(String embed, List<PublicDocument> ready, List<NotReadyDocument> notReady,
                         List<Map<String, Object>> history) {

    private static final Set<String> TYPES = Set.of("DART", "IR", "PRELIM");
    private static final int KEY_MAX = 200;
    private static final int VERSION_MAX = 255;
    private static final int SHA256_MAX = 64;
    private static final int SUMMARY_MAX = 10_000;
    private static final int SUMMARY_VERSION_MAX = 100;
    /** 실행 이력에 남기는 필드. 적재 결과 목록(document-loading.md 5.4)에서 고른다. */
    private static final List<String> HISTORY_FIELDS = List.of("documentKey", "docVersion", "corpCode", "docType", "title",
            "publishedDate", "validTo", "sha256", "sourceFile", "docJson", "parseStatus", "ready", "reason", "chunks",
            "units", "storedChunks", "storedUnits");
    /** 사유 코드 모양: {@code stored_count_mismatch}, {@code load_failed:ValueError}. 다르면 {@code unknown}. */
    private static final Pattern REASON = Pattern.compile("[a-z_]{1,50}(:[A-Za-z0-9_]{1,80})?");

    /**
     * 결과에서 공용 문서 목록을 읽는다.
     *
     * @param companies DART 고유번호 → 회사 이름
     * @throws IllegalArgumentException 목록·항목 모양이 계약과 다르거나, 준비된 문서가 있는데 임베딩 모델이 없을 때
     */
    static DataSyncDocuments from(Map<?, ?> result, Map<String, String> companies) {
        Object embed = result.get("embed");
        if (embed != null && !(embed instanceof String s && !s.isBlank())) {
            throw new IllegalArgumentException("적재 결과의 임베딩 모델 형식이 올바르지 않습니다.");
        }
        Object raw = result.get("documentList");
        if (raw == null) {
            raw = List.of();
        }
        if (!(raw instanceof List<?> items)) {
            throw new IllegalArgumentException("적재 결과의 문서 목록이 목록이 아닙니다.");
        }
        List<PublicDocument> ready = new ArrayList<>();
        List<NotReadyDocument> notReady = new ArrayList<>();
        List<Map<String, Object>> history = new ArrayList<>();
        for (Object item : items) {
            if (!(item instanceof Map<?, ?> m) || !(m.get("ready") instanceof Boolean isReady)) {
                throw new IllegalArgumentException("적재 결과의 문서 항목 형식이 올바르지 않습니다.");
            }
            if (isReady) {
                ready.add(document(m, companies));
            } else {
                notReady.add(new NotReadyDocument(optional(m, "documentKey"), optional(m, "docVersion"),
                        optional(m, "docType"), reason(m.get("reason"))));
            }
            Map<String, Object> kept = new LinkedHashMap<>();
            HISTORY_FIELDS.forEach(field -> kept.put(field, m.get(field)));
            history.add(kept);
        }
        if (embed == null && !ready.isEmpty()) {
            throw new IllegalArgumentException("준비된 공용 문서가 있는데 임베딩 모델이 없습니다.");
        }
        return new DataSyncDocuments((String) embed, List.copyOf(ready), List.copyOf(notReady), List.copyOf(history));
    }

    /** 준비된 문서 하나를 읽는다. 내용 버전은 그 문서 키로 시작해야 한다({@code 문서 키@지문}). */
    private static PublicDocument document(Map<?, ?> m, Map<String, String> companies) {
        String key = text(m, "documentKey", KEY_MAX);
        String version = text(m, "docVersion", VERSION_MAX);
        if (!version.startsWith(key + "@") || version.length() == key.length() + 1) {
            throw new IllegalArgumentException("내용 버전이 문서 키와 맞지 않습니다: " + version);
        }
        String corpCode = text(m, "corpCode", KEY_MAX);
        String company = companies.get(corpCode);
        if (company == null) {
            throw new IllegalArgumentException("회사 이름이 설정되지 않은 고유번호입니다: " + corpCode);
        }
        String type = text(m, "docType", KEY_MAX);
        if (!TYPES.contains(type)) {
            throw new IllegalArgumentException("알 수 없는 공용 문서 종류입니다: " + type);
        }
        Object title = m.get("title");
        LocalDate publishedDate = date(m.get("publishedDate"), "publishedDate");
        if (publishedDate == null) {
            throw new IllegalArgumentException("공용 문서의 발행일이 없습니다: " + key);
        }
        // 잠정실적 글처럼 원본 파일이 따로 없는 문서는 지문이 빈 문자열로 온다. 없는 것으로 본다
        Object sha256 = m.get("sha256") instanceof String s && s.isBlank() ? null : m.get("sha256");
        if (sha256 != null && !(sha256 instanceof String s && s.length() <= SHA256_MAX)) {
            throw new IllegalArgumentException("원본 지문 형식이 올바르지 않습니다: " + key);
        }
        String summary = bounded(m.get("summary"), SUMMARY_MAX);
        String summaryVersion = bounded(m.get("summaryVersion"), SUMMARY_VERSION_MAX);
        boolean summarized = summary != null && summaryVersion != null;
        return new PublicDocument(key, version, company, type,
                title instanceof String t && !t.isBlank() ? t.strip() : key,
                publishedDate, date(m.get("validTo"), "validTo"), (String) sha256,
                summarized ? summary : null, summarized ? summaryVersion : null);
    }

    private static String bounded(Object value, int max) {
        return value instanceof String s && !s.isBlank() && s.length() <= max ? s : null;
    }

    /** 준비되지 않은 문서의 값. 문자열이 아니면 비운다(경고 표시용이라 계약 위반으로 보지 않는다). */
    private static String optional(Map<?, ?> m, String field) {
        return m.get(field) instanceof String s && !s.isBlank() && s.length() <= VERSION_MAX ? s : null;
    }

    /** 사유 코드. 모양이 다르면 예외 원문·경로가 섞였을 수 있어 {@code unknown}으로 바꾼다. */
    private static String reason(Object value) {
        return value instanceof String s && REASON.matcher(s).matches() ? s : "unknown";
    }

    private static String text(Map<?, ?> m, String field, int max) {
        if (!(m.get(field) instanceof String s) || s.isBlank() || s.length() > max) {
            throw new IllegalArgumentException("공용 문서의 " + field + " 형식이 올바르지 않습니다.");
        }
        return s;
    }

    /** {@code yyyy-MM-dd} 날짜. 비어 있으면 {@code null}. */
    private static LocalDate date(Object value, String field) {
        if (value == null) {
            return null;
        }
        try {
            return LocalDate.parse((String) value);
        } catch (ClassCastException | DateTimeParseException e) {
            throw new IllegalArgumentException("공용 문서의 " + field + " 형식이 올바르지 않습니다.", e);
        }
    }
}
