package com.telescope.research.datasync.service;

import com.telescope.research.datasync.dto.DataSyncReport;
import com.telescope.research.datasync.dto.DataSyncRunResponse;
import com.telescope.research.datasync.dto.DataSyncWarnings;
import com.telescope.research.infra.slack.SlackMessage;
import com.telescope.research.job.entity.JobStatus;
import org.junit.jupiter.api.Test;

import java.time.LocalDateTime;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

/** 적재 결과 슬랙 글의 구분(완료·확인 필요·변경 없음·판 유지·실패), 미리보기 글, 표 블록의 내용. */
class DataSyncReportMessageTest {

    static final LocalDateTime START = LocalDateTime.of(2026, 12, 9, 3, 0, 0);

    DataSyncRunResponse run(JobStatus status, long seconds, String error, Long versionId, DataSyncWarnings warnings, Long requestedBy) {
        return new DataSyncRunResponse(12L, "dart_xbrl", requestedBy, START, 30L, status, START, START.plusSeconds(seconds), error,
                versionId, versionId != null, warnings, false);
    }

    DataSyncWarnings warnings(List<String> failed, int rawOnly, int pending, Boolean kept, String reason) {
        return new DataSyncWarnings(failed, rawOnly, pending, List.of(), kept, reason);
    }

    DataSyncReport report() {
        Map<String, Map<String, Integer>> collected = new LinkedHashMap<>();
        collected.put("xbrl", Map.of("new", 4, "existing", 130, "missing", 2));
        collected.put("prelim", Map.of("new", 1, "existing", 44));
        collected.put("disclosure", Map.of("new", 18, "existing", 1240, "missing", 3));
        collected.put("news", Map.of("new", 52, "existing", 410, "failed", 4, "searched", 61));
        collected.put("market", Map.of("ok", 8));
        collected.put("document", Map.of("new", 2, "existing", 78, "pending", 1));
        collected.put("ir", Map.of("new", 0, "existing", 24));
        return new DataSyncReport(collected,
                Map.of("prelim", Map.of("filings", 38), "news", Map.of("articles", 3812, "with_body", 3100),
                        "market", Map.of("price_rows", 42310, "symbols", 12)),
                Map.of("financials", "rebuilt", "prelim", "rebuilt", "market", "rebuilt", "news", "rebuilt",
                        "disclosures", "skipped", "documents", "rebuilt"),
                List.of(new DataSyncReport.Step("collect", 372, false), new DataSyncReport.Step("taxonomy", 3, false),
                        new DataSyncReport.Step("load", 1000, false), new DataSyncReport.Step("load.financials", 185, false),
                        new DataSyncReport.Step("load.prelim", 12, false), new DataSyncReport.Step("load.news", 270, false),
                        new DataSyncReport.Step("load.market", 40, false), new DataSyncReport.Step("load.documents", 550, false),
                        new DataSyncReport.Step("load.doc_tables", 0.4, false), new DataSyncReport.Step("load.links", 20, false),
                        new DataSyncReport.Step("load.disclosures", 0, true), new DataSyncReport.Step("upload", 8, false)),
                126, 4, Map.of("IR", 24, "REPORT", 190));
    }

    @SuppressWarnings("unchecked")
    List<List<String>> tableTexts(SlackMessage message) {
        Map<String, Object> table = message.blocks().stream().filter(b -> "table".equals(b.get("type"))).findFirst().orElseThrow();
        return ((List<List<Map<String, Object>>>) table.get("rows")).stream()
                .map(row -> row.stream().map(c -> (String) c.get("text")).toList()).toList();
    }

    @SuppressWarnings("unchecked")
    List<String> blockTexts(SlackMessage message, String type) {
        return message.blocks().stream().filter(b -> type.equals(b.get("type"))).flatMap(b -> {
            if (b.get("fields") != null) {
                return ((List<Map<String, Object>>) b.get("fields")).stream().map(f -> (String) f.get("text"));
            }
            if (b.get("elements") != null) {
                return ((List<Map<String, Object>>) b.get("elements")).stream().map(f -> (String) f.get("text"));
            }
            return java.util.stream.Stream.of((String) ((Map<String, Object>) b.get("text")).get("text"));
        }).toList();
    }

    @Test
    void 성공이면_종류별_표와_요약_칸과_단계_시간을_싣는다() {
        SlackMessage message = DataSyncReportMessage.format(
                run(JobStatus.SUCCEEDED, 1384, null, 23L, warnings(List.of(), 0, 0, false, null), null), report());

        assertThat(blockTexts(message, "header")).containsExactly("데이터 적재 완료 · 실행 #12 (예약)");
        assertThat(blockTexts(message, "section")).containsExactly("*소요 시간*\n23분 4초", "*판*\n#23 (활성)",
                "*재무제표 공시*\n126건 (정정 반영 4)", "*공용 문서*\n214건");
        assertThat(tableTexts(message)).containsExactly(
                List.of("종류", "새로 받음", "이미 있음", "적재", "시간", "비고"),
                List.of("재무제표(XBRL)", "4", "130", "재작성 · 공시 126건", "3분 5초", "XBRL 없음 2"),
                List.of("잠정실적", "1", "44", "재작성 · 38건", "12초", "-"),
                List.of("수시공시", "18", "1,240", "건너뜀", "-", "DART에 없음 3"),
                List.of("뉴스", "52", "410", "재작성 · 기사 3,812건 (본문 3,100)", "4분 30초", "검색 새 기사 61 · 원문 실패 4"),
                List.of("시세", "수집 성공", "-", "재작성 · 42,310행 (종목 12개)", "40초", "-"),
                List.of("정기공시 원문·IR", "2", "102", "재작성 · 문서 214건", "9분 10초", "대기 1"));
        assertThat(blockTexts(message, "context")).containsExactly("*단계 시간* 수집 6분 12초 · 택소노미 3초 · 적재 16분 40초 · 선 20초 · 업로드 8초");
        assertThat(message.text()).startsWith("데이터 적재 완료 · 실행 #12 (예약)").contains("소요 시간: 23분 4초").contains("받은 공용 문서: 214건");
    }

    @Test
    void 실패한_단계가_있으면_확인_필요로_구분하고_경고를_표_아래에_싣는다() {
        SlackMessage message = DataSyncReportMessage.format(
                run(JobStatus.SUCCEEDED, 3723, null, 24L, warnings(List.of("news", "market"), 3, 2, false, null), 5L), report());

        assertThat(blockTexts(message, "header")).containsExactly("데이터 적재 완료: 확인 필요 · 실행 #12 (관리자 직접)");
        assertThat(blockTexts(message, "section")).contains("*실패한 단계* news, market\n*원본 글만 넣은 문서* 3건\n*다시 시도 대기* 2건");
        assertThat(blockTexts(message, "section").getFirst()).isEqualTo("*소요 시간*\n1시간 2분 3초");
    }

    @Test
    void 변경_없음이면_건너뜀과_지금_판_유지를_알린다() {
        DataSyncReport skipped = new DataSyncReport(Map.of("xbrl", Map.of("new", 0, "existing", 134)), Map.of(),
                Map.of("financials", "skipped", "documents", "skipped"), List.of(new DataSyncReport.Step("collect", 40, false)),
                null, null, Map.of());

        SlackMessage message = DataSyncReportMessage.format(
                run(JobStatus.SUCCEEDED, 42, null, null, warnings(List.of(), 0, 0, true, DataSyncWarnings.KEPT_UNCHANGED), null), skipped);

        assertThat(blockTexts(message, "header")).containsExactly("데이터 적재 완료: 변경 없음 · 실행 #12 (예약)");
        assertThat(blockTexts(message, "section")).contains("*판*\n지금 판 유지 (모든 단계의 입력이 지난 판과 같음)");
        assertThat(tableTexts(message).get(1)).containsExactly("재무제표(XBRL)", "0", "134", "건너뜀", "-", "-");
        assertThat(message.text()).contains("지금 판 유지: 모든 단계의 입력이 지난 판과 같음");
    }

    @Test
    void 공시_IR이_모두_실패해_판을_유지하면_주의로_알린다() {
        SlackMessage message = DataSyncReportMessage.format(
                run(JobStatus.SUCCEEDED, 610, null, null,
                        warnings(List.of("documents"), 0, 0, true, DataSyncWarnings.KEPT_DOCUMENTS_FAILED), null), null);

        assertThat(blockTexts(message, "header")).containsExactly("데이터 적재 주의 · 실행 #12 (예약)");
        assertThat(message.text()).contains("지금 판 유지: 공시·IR 적재가 모두 실패").contains("실패한 단계 documents");
        assertThat(message.blocks()).noneMatch(b -> "table".equals(b.get("type")));
    }

    @Test
    void 요약이_없으면_표_없이_요약_칸만_싣는다() {
        SlackMessage message = DataSyncReportMessage.format(
                run(JobStatus.SUCCEEDED, 60, null, 5L, warnings(List.of(), 0, 0, false, null), null), null);

        assertThat(message.blocks()).noneMatch(b -> "table".equals(b.get("type")) || "context".equals(b.get("type")));
        assertThat(blockTexts(message, "section")).containsExactly("*소요 시간*\n1분 0초", "*판*\n#5 (활성)");
    }

    @Test
    void 실패하면_사유를_싣고_길면_자른다() {
        SlackMessage shortText = DataSyncReportMessage.format(
                run(JobStatus.FAILED, 95, "ai 서비스가 아직 지원하지 않는 작업입니다.", null, null, null), null);
        SlackMessage longText = DataSyncReportMessage.format(run(JobStatus.FAILED, 95, "가".repeat(500), null, null, null), null);

        assertThat(blockTexts(shortText, "header")).containsExactly("데이터 적재 실패 · 실행 #12 (예약)");
        assertThat(blockTexts(shortText, "section")).contains("*사유*\nai 서비스가 아직 지원하지 않는 작업입니다.");
        assertThat(shortText.text()).contains("사유: ai 서비스가 아직 지원하지 않는 작업입니다.");
        assertThat(longText.text()).contains("사유: " + "가".repeat(300) + "…").doesNotContain("가".repeat(301));
    }

    @Test
    void 사유가_없으면_알_수_없음으로_쓰고_시각이_없으면_소요_시간을_뺀다() {
        DataSyncRunResponse noTimes = new DataSyncRunResponse(1L, "dart_xbrl", null, START, 2L, JobStatus.FAILED, null, null,
                null, null, false, null, false);

        SlackMessage message = DataSyncReportMessage.format(noTimes, null);

        assertThat(message.text()).contains("사유: 알 수 없음").doesNotContain("소요 시간");
    }
}
