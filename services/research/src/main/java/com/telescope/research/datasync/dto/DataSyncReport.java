package com.telescope.research.datasync.dto;

import java.util.List;
import java.util.Map;

/**
 * 적재 결과에서 알림에 쓰는 숫자만 골라 둔 요약. 파일 경로와 예외 원문은 담지 않는다.
 *
 * @param collected     종류별 수집 합계(회사 합산). 종류: xbrl, document, prelim, disclosure, ir, news, market.
 *                      항목: new(새로 받음), existing(이미 있음), missing(원천에 없음), pending(대기), failed(실패), searched(뉴스 검색 새 기사),
 *                      ok(시세 성공 수)
 * @param loaded        단계별 적재 건수. 단계: prelim, market, news, disclosures
 * @param stages        단계별 처리({@code rebuilt}·{@code skipped})
 * @param timings       단계별 시간
 * @param filings       재무제표 공시 수
 * @param replaced      정정을 반영한 수
 * @param documentTypes 공용 문서 종류별 건수
 */
public record DataSyncReport(
        Map<String, Map<String, Integer>> collected,
        Map<String, Map<String, Integer>> loaded,
        Map<String, String> stages,
        List<Step> timings,
        Integer filings,
        Integer replaced,
        Map<String, Integer> documentTypes
) {

    public DataSyncReport {
        collected = collected == null ? Map.of() : collected;
        loaded = loaded == null ? Map.of() : loaded;
        stages = stages == null ? Map.of() : stages;
        timings = timings == null ? List.of() : timings;
        documentTypes = documentTypes == null ? Map.of() : documentTypes;
    }

    /**
     * 단계 하나의 시간.
     *
     * @param step    단계 이름({@code collect}, {@code load}, {@code load.news} 등)
     * @param seconds 걸린 시간(초)
     * @param skipped 바뀌지 않아 건너뛰었는지
     */
    public record Step(String step, double seconds, boolean skipped) {
    }

    /** 종류의 항목 값. 없으면 {@code null}. */
    public Integer collected(String category, String key) {
        Map<String, Integer> values = collected.get(category);
        return values == null ? null : values.get(key);
    }

    /** 단계 적재 건수. 없으면 {@code null}. */
    public Integer loaded(String step, String key) {
        Map<String, Integer> values = loaded.get(step);
        return values == null ? null : values.get(key);
    }

    /** 공용 문서 전체 건수. */
    public int documentTotal() {
        return documentTypes.values().stream().mapToInt(Integer::intValue).sum();
    }

    /** 건너뛰지 않은 단계들의 시간 합. 하나도 없으면 {@code null}. */
    public Double seconds(String... steps) {
        double total = 0;
        boolean found = false;
        for (Step t : timings) {
            for (String name : steps) {
                if (t.step().equals(name) && !t.skipped()) {
                    total += t.seconds();
                    found = true;
                }
            }
        }
        return found ? total : null;
    }
}
