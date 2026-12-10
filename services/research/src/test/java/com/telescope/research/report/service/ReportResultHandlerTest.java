package com.telescope.research.report.service;

import com.telescope.common.config.JpaAuditingConfig;
import com.telescope.common.test.TestcontainersConfig;
import com.telescope.research.job.entity.Job;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.repository.JobRepository;
import com.telescope.research.report.entity.Report;
import com.telescope.research.report.entity.ReportRun;
import com.telescope.research.report.repository.ReportRepository;
import com.telescope.research.report.repository.ReportRunRepository;
import com.telescope.research.summary.service.SummaryJson;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.context.annotation.Import;
import tools.jackson.databind.JsonNode;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Consumer;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/**
 * 보고서 결과 재확인과 저장(#830, api-spec.md 7.12 "저장 때 재확인"). 범위(카드 ID)와 모양만 보고 숫자는 다시 계산하지 않는다.
 */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfig.class, JpaAuditingConfig.class, ReportResultHandler.class})
class ReportResultHandlerTest {

    @Autowired ReportResultHandler handler;
    @Autowired ReportRepository reportRepository;
    @Autowired ReportRunRepository runRepository;
    @Autowired JobRepository jobRepository;

    Long jobId;
    Long runId;

    @BeforeEach
    void setUp() {
        Report report = reportRepository.save(Report.start(5L, 1L, "{}", LocalDate.of(2026, 3, 31), null, "[]", "[]",
                7L, "web"));
        jobId = jobRepository.save(Job.create(JobType.REPORT)).getId();
        runId = runRepository.save(ReportRun.start(report.getId(), 0, "k", "SKT 영업이익",
                "[\"m1\", \"t1\", \"t2\", \"s1\"]", jobId)).getId();
    }

    @Test
    void 결과_처리는_보고서_작업을_맡는다() {
        assertThat(handler.jobType()).isEqualTo(JobType.REPORT);
    }

    @Test
    void 맞는_결과를_저장한다() {
        handler.saveResult(jobId, result(r -> { }));

        JsonNode saved = SummaryJson.read(runRepository.findById(runId).orElseThrow().getResult());
        assertThat(saved.path("report").path("title").asString()).isEqualTo("영업이익이 늘었다");
        assertThat(saved.path("report").path("sections").get(0).path("blocks")).hasSize(3);
    }

    @Test
    void 모르는_결과판은_저장하지_않는다() {
        Map<String, Object> result = result(r -> { });
        result.put("schemaVersion", 2);

        assertThatThrownBy(() -> handler.saveResult(jobId, result)).isInstanceOf(IllegalStateException.class);
        assertThat(runRepository.findById(runId).orElseThrow().getResult()).isNull();
    }

    @Test
    void 묶음_카드가_실행과_다르면_저장하지_않는다() {
        assertThatThrownBy(() -> handler.saveResult(jobId, result(r -> bundle(r).put("cardIds", List.of("m1", "t1")))))
                .isInstanceOf(IllegalStateException.class);
    }

    @Test
    @SuppressWarnings("unchecked")
    void 블록이나_부록의_카드가_묶음_밖이면_저장하지_않는다() {
        assertThatThrownBy(() -> handler.saveResult(jobId, result(r -> block(r, 1).put("cardId", "t9"))))
                .isInstanceOf(IllegalStateException.class);
        assertThatThrownBy(() -> handler.saveResult(jobId, result(r ->
                ((List<Map<String, Object>>) block(r, 2).get("inputs")).get(1).put("cardId", "t9"))))
                .isInstanceOf(IllegalStateException.class);
        for (String part : List.of("appendix", "basis", "aiCards")) {
            assertThatThrownBy(() -> handler.saveResult(jobId, result(r ->
                    ((List<Map<String, Object>>) r.get(part)).get(0).put("cardId", "t9"))))
                    .as(part).isInstanceOf(IllegalStateException.class);
        }
        assertThat(runRepository.findById(runId).orElseThrow().getResult()).isNull();
    }

    @Test
    @SuppressWarnings("unchecked")
    void 참고_의견의_목표가_금액과_상승률은_지우고_저장한다() {
        handler.saveResult(jobId, result(r -> {
            Map<String, Object> opinion = ((List<Map<String, Object>>) r.get("opinions")).get(0);
            opinion.put("targetPrice", 61000);
            opinion.put("upside", 0.17);
        }));

        JsonNode opinion = SummaryJson.read(runRepository.findById(runId).orElseThrow().getResult())
                .path("report").path("opinions").get(0);
        assertThat(opinion.has("targetPrice")).isFalse();
        assertThat(opinion.has("upside")).isFalse();
        assertThat(opinion.path("opinion").path("label").asString()).isEqualTo("BUY");
        assertThat(opinion.path("company").asString()).isEqualTo("SKT");
    }

    @Test
    @SuppressWarnings("unchecked")
    void 참고_의견의_현재_주가와_근거_종류와_빠진_입력은_남긴다() {
        handler.saveResult(jobId, result(r -> {
            Map<String, Object> opinion = ((List<Map<String, Object>>) r.get("opinions")).get(0);
            opinion.put("currentPrice", Map.of("value", 52300, "unit", "원", "date", "2026-03-31"));
            opinion.put("evidenceTypes", List.of(Map.of("type", "segment", "name", "사업부", "prob", 0.41)));
            opinion.put("missingInputs", List.of("직전 리포트", "잠정실적"));
            opinion.put("targetPrice", 61000);
        }));

        JsonNode opinion = SummaryJson.read(runRepository.findById(runId).orElseThrow().getResult())
                .path("report").path("opinions").get(0);
        assertThat(opinion.path("currentPrice").path("value").asInt()).isEqualTo(52300);
        assertThat(opinion.path("evidenceTypes").get(0).path("name").asString()).isEqualTo("사업부");
        assertThat(opinion.path("missingInputs").size()).isEqualTo(2);
        assertThat(opinion.has("targetPrice")).isFalse();
    }

    @Test
    void 계약_밖_최상위_칸은_버린다() {
        Map<String, Object> result = result(r -> { });
        result.put("debug", Map.of("prompt", "…"));

        handler.saveResult(jobId, result);

        JsonNode saved = SummaryJson.read(runRepository.findById(runId).orElseThrow().getResult());
        List<String> fields = new ArrayList<>(saved.propertyNames());
        assertThat(fields).containsExactlyInAnyOrder("schemaVersion", "report", "meta");
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> bundle(Map<String, Object> report) {
        return (Map<String, Object>) report.get("bundle");
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> block(Map<String, Object> report, int index) {
        List<Map<String, Object>> sections = (List<Map<String, Object>>) report.get("sections");
        return ((List<Map<String, Object>>) sections.get(0).get("blocks")).get(index);
    }

    /** 계약 2.21 모양의 결과. {@code change}로 보고서 칸을 바꾼다. */
    private static Map<String, Object> result(Consumer<Map<String, Object>> change) {
        Map<String, Object> report = new LinkedHashMap<>();
        report.put("title", "영업이익이 늘었다");
        report.put("lead", "요약");
        report.put("bundle", new LinkedHashMap<>(Map.of("name", "SKT 영업이익",
                "cardIds", List.of("m1", "t1", "t2", "s1"), "memoCardIds", List.of("m1"))));
        report.put("quarter", "2026년 1분기");
        report.put("asOfDate", "2026-03-31");
        List<Map<String, Object>> blocks = new ArrayList<>(List.of(
                new LinkedHashMap<>(Map.of("id", "b1", "type", "text", "text", "문단 [[b2]]")),
                new LinkedHashMap<>(Map.of("id", "b2", "type", "table", "evidenceNo", 1, "cardId", "t1",
                        "rows", List.of(5), "cols", List.of(0))),
                new LinkedHashMap<>(Map.of("id", "b3", "type", "calc", "evidenceNo", 2, "op", "growth",
                        "inputs", new ArrayList<>(List.of(new LinkedHashMap<>(Map.of("cardId", "t1", "r", 5, "c", 0)),
                                new LinkedHashMap<>(Map.of("cardId", "t1", "r", 5, "c", 1))))))));
        report.put("sections", List.of(new LinkedHashMap<>(Map.of("heading", "흐름", "blocks", blocks))));
        report.put("notes", List.of());
        report.put("opinions", new ArrayList<>(List.of(new LinkedHashMap<>(Map.of("company", "SKT", "status", "OK",
                "opinion", Map.of("label", "BUY"), "targetDirection", Map.of("label", "UP"))))));
        report.put("opinionsSkippedReason", null);
        report.put("aiCards", new ArrayList<>(List.of(new LinkedHashMap<>(Map.of("cardId", "s1", "kind", "summary")))));
        report.put("appendix", new ArrayList<>(List.of(new LinkedHashMap<>(Map.of("cardId", "t2", "kind", "table")))));
        report.put("basis", new ArrayList<>(List.of(new LinkedHashMap<>(Map.of("cardId", "m1", "kind", "memo")))));
        change.accept(report);
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("schemaVersion", 1);
        result.put("report", report);
        result.put("meta", Map.of("warnings", List.of(), "resubmits", 0, "toolCalls", 4, "forced", false));
        return result;
    }
}
