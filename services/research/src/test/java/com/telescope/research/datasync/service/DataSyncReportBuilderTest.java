package com.telescope.research.datasync.service;

import com.telescope.research.datasync.dto.DataSyncReport;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

/** 적재 결과에서 알림용 요약을 만드는 규칙: 회사 합산, 종류별 항목, 모양이 달라도 예외 없이 읽을 수 있는 값만. */
class DataSyncReportBuilderTest {

    Map<String, Object> corp(int xbrlSaved, int docSaved, int newsPages) {
        return Map.of(
                "saved", xbrlSaved, "exists", 30, "no_xbrl", 1,
                "document", Map.of("saved", docSaved, "exists", 20, "missing_on_dart", 1, "pending", 0),
                "prelim", Map.of("saved", 0, "exists", 11, "missing_on_dart", 0, "pending", 0),
                "disclosure", Map.of("saved", 5, "exists", 300, "missing_on_dart", 2, "pending", 1, "list_error", "DartError"),
                "ir", Map.of("wanted", 10, "saved", 1, "missing", List.of("a", "b")),
                "market", Map.of("company", "exists", "price", Map.of("error", "HTTPError")),
                "news", Map.of("naver", Map.of("pages", 3, "items", 7),
                        "pages", Map.of("saved", newsPages, "exists", 100, "failed", 1, "disallowed", 0, "left", 2)));
    }

    @Test
    void 회사별_수집_통계를_종류별로_합산한다() {
        Map<String, Object> result = Map.of("collected", Map.of("00159023", corp(2, 1, 10), "00190321", corp(1, 0, 5)));

        DataSyncReport report = DataSyncReportBuilder.from(result);

        assertThat(report.collected("xbrl", "new")).isEqualTo(3);
        assertThat(report.collected("xbrl", "existing")).isEqualTo(60);
        assertThat(report.collected("xbrl", "missing")).isEqualTo(2);
        assertThat(report.collected("document", "new")).isEqualTo(1);
        assertThat(report.collected("disclosure", "missing")).isEqualTo(4);
        assertThat(report.collected("disclosure", "pending")).isEqualTo(2);
        assertThat(report.collected("disclosure", "failed")).isEqualTo(2);
        assertThat(report.collected("ir", "new")).isEqualTo(2);
        assertThat(report.collected("ir", "existing")).isEqualTo(14);
        assertThat(report.collected("ir", "missing")).isEqualTo(4);
        assertThat(report.collected("news", "new")).isEqualTo(15);
        assertThat(report.collected("news", "searched")).isEqualTo(14);
        assertThat(report.collected("news", "failed")).isEqualTo(2);
        assertThat(report.collected("news", "pending")).isEqualTo(4);
        assertThat(report.collected("market", "ok")).isEqualTo(2);
        assertThat(report.collected("market", "failed")).isEqualTo(2);
    }

    @Test
    void 적재_건수와_단계와_시간과_문서_종류를_읽는다() {
        Map<String, Object> result = Map.of(
                "filings", 126, "replaced", 4,
                "loaded", Map.of("news", Map.of("articles", 3812, "with_body", 3100), "market", Map.of("price_rows", 42310)),
                "stages", Map.of("news", "rebuilt", "market", "skipped", "bad", 1),
                "timings", List.of(Map.of("step", "collect", "seconds", 372.5, "skipped", false),
                        Map.of("step", "load.news", "seconds", 0, "skipped", true), Map.of("seconds", 3), "x"),
                "documentList", List.of(Map.of("docType", "IR"), Map.of("docType", "IR"), Map.of("docType", "REPORT"), Map.of()));

        DataSyncReport report = DataSyncReportBuilder.from(result);

        assertThat(report.filings()).isEqualTo(126);
        assertThat(report.replaced()).isEqualTo(4);
        assertThat(report.loaded("news", "articles")).isEqualTo(3812);
        assertThat(report.loaded("market", "price_rows")).isEqualTo(42310);
        assertThat(report.stages()).containsExactly(Map.entry("news", "rebuilt"), Map.entry("market", "skipped"));
        assertThat(report.timings()).hasSize(2);
        assertThat(report.seconds("collect")).isEqualTo(372.5);
        assertThat(report.seconds("load.news")).isNull();
        assertThat(report.documentTypes()).containsEntry("IR", 2).containsEntry("REPORT", 1).containsEntry("기타", 1);
        assertThat(report.documentTotal()).isEqualTo(4);
    }

    @Test
    void 모양이_달라도_예외_없이_읽을_수_있는_값만_담는다() {
        Map<String, Object> result = Map.of("collected", "x", "loaded", List.of(), "stages", 3, "timings", Map.of(),
                "filings", -1, "documentList", "x");

        DataSyncReport report = DataSyncReportBuilder.from(result);

        assertThat(report.collected()).isEmpty();
        assertThat(report.loaded()).isEmpty();
        assertThat(report.filings()).isNull();
        assertThat(report.documentTotal()).isZero();
    }

    @Test
    void JSON으로_저장하고_다시_읽는다_읽지_못하면_null이다() {
        Map<String, Object> result = Map.of("filings", 7, "stages", Map.of("news", "rebuilt"),
                "timings", List.of(Map.of("step", "load", "seconds", 12.5, "skipped", false)));

        DataSyncReport read = DataSyncJson.readReport(DataSyncJson.reportJson(result));

        assertThat(read.filings()).isEqualTo(7);
        assertThat(read.seconds("load")).isEqualTo(12.5);
        assertThat(DataSyncJson.readReport(null)).isNull();
        assertThat(DataSyncJson.readReport("{깨짐")).isNull();
    }
}
