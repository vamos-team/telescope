package com.telescope.research.infra.python;

import org.junit.jupiter.api.Test;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

/** 가짜 검토 결과가 계약 모양이고, 근거가 요청의 캔버스·허용 문서 안에 있으며 기준 시점을 넘지 않는지(#218). */
class PythonAiClientStubAnalysisTest {

    @Test
    @SuppressWarnings("unchecked")
    void 가짜_검토_결과는_요청의_표_카드와_허용_문서만_근거로_든다() {
        AnalysisRequest request = new AnalysisRequest("12", LocalDate.of(2026, 3, 31), null, null,
                List.of(new AllowedDocument("17", "41", AllowedDocument.Role.EVIDENCE, "SKT", LocalDate.of(2026, 2, 10), null)),
                new AnalysisRequest.CanvasSnapshot(5L, 120L, "2026년 1분기", List.of(
                        Map.of("id", "t1", "kind", "table", "tableId", "SKT_2026Q1_is", "rows", List.of(3, 5),
                                "cols", List.of(0, 1)),
                        Map.of("id", "d1", "kind", "dash", "panel", "kpi")), List.of()));

        Map<String, Object> result = PythonAiClientStub.fakeAnalysisResult(request);

        assertThat(result).containsEntry("schemaVersion", 1);
        Map<String, Object> review = (Map<String, Object>) result.get("review");
        Map<String, Object> claim = ((List<Map<String, Object>>) review.get("claims")).getFirst();
        assertThat((List<Map<String, Object>>) claim.get("evidence"))
                .extracting(e -> e.get("cite"), e -> e.get("publishedDate"))
                .containsExactly(org.assertj.core.groups.Tuple.tuple("[SKT_2026Q1_is#r3c0]", "2026-03-31"),
                        org.assertj.core.groups.Tuple.tuple("[doc:41]", "2026-02-10"));
        Map<String, Object> meta = (Map<String, Object>) result.get("meta");
        assertThat((List<Object>) meta.get("skippedCards")).containsExactly(Map.of("cardId", "d1", "reason", "DASH_NOT_SUPPORTED"));
        assertThat((List<String>) meta.get("warnings")).contains(PythonAiClientStub.FAKE_NOTICE).hasSize(2);
    }

    @Test
    void 분석_작업이_끝나면_상태_조회에_가짜_검토_결과가_실린다() throws InterruptedException {
        PythonAiClientStub stub = new PythonAiClientStub();
        String jobId = stub.startAnalysis(new AnalysisRequest("12", LocalDate.of(2026, 3, 31), null, null, List.of(),
                new AnalysisRequest.CanvasSnapshot(5L, 0L, "2026년 1분기", List.of(), List.of()))).jobId();

        JobStatusResponse status = stub.getJobStatus(com.telescope.research.job.entity.JobType.ANALYSIS, jobId);
        for (int i = 0; i < 40 && status.status() != AiJobStatus.SUCCEEDED; i++) {
            Thread.sleep(100);
            status = stub.getJobStatus(com.telescope.research.job.entity.JobType.ANALYSIS, jobId);
        }

        assertThat(status.status()).isEqualTo(AiJobStatus.SUCCEEDED);
        assertThat(status.result()).isInstanceOf(Map.class);
        assertThat(((Map<?, ?>) status.result()).keySet()).map(Object::toString).contains("schemaVersion", "review", "meta");
    }

    @Test
    @SuppressWarnings("unchecked")
    void 표_ID가_비었거나_없는_표_카드는_건너뛰고_다음_표_카드를_근거로_든다() {
        AnalysisRequest request = new AnalysisRequest("12", LocalDate.of(2026, 3, 31), null, null, List.of(),
                new AnalysisRequest.CanvasSnapshot(5L, 0L, "2026년 1분기", List.of(
                        Map.of("id", "t0", "kind", "table", "tableId", " ", "rows", List.of(1), "cols", List.of(0)),
                        Map.of("id", "t1", "kind", "table", "rows", List.of(1), "cols", List.of(0)),
                        Map.of("id", "t2", "kind", "table", "tableId", "KT_2026Q1_is", "rows", List.of(2), "cols", List.of(1))),
                        List.of()));

        Map<String, Object> review = (Map<String, Object>) PythonAiClientStub.fakeAnalysisResult(request).get("review");
        Map<String, Object> claim = ((List<Map<String, Object>>) review.get("claims")).getFirst();
        assertThat((List<Map<String, Object>>) claim.get("evidence"))
                .extracting(e -> e.get("cite")).containsExactly("[KT_2026Q1_is#r2c1]");
    }

    @Test
    void 최근_작업만_남기고_오래된_작업은_지운다() {
        PythonAiClientStub stub = new PythonAiClientStub();
        AnalysisRequest request = new AnalysisRequest("12", LocalDate.of(2026, 3, 31), null, null, List.of(),
                new AnalysisRequest.CanvasSnapshot(5L, 0L, "2026년 1분기", List.of(), List.of()));
        String oldest = stub.startAnalysis(request).jobId();
        String latest = oldest;
        for (int i = 0; i < PythonAiClientStub.MAX_TRACKED_JOBS; i++) {
            latest = stub.startAnalysis(request).jobId();
        }

        org.assertj.core.api.Assertions.assertThatThrownBy(() ->
                        stub.getJobStatus(com.telescope.research.job.entity.JobType.ANALYSIS, oldest))
                .isInstanceOf(AiJobNotFoundException.class);
        assertThat(stub.getJobStatus(com.telescope.research.job.entity.JobType.ANALYSIS, latest)).isNotNull();
    }

    @Test
    @SuppressWarnings("unchecked")
    void 가짜_질문_결과는_고른_주장의_근거만_들고_가정은_발행일이_있는_첫_근거로_만든다() {
        PredictionRequest request = new PredictionRequest("7", "12", LocalDate.of(2026, 3, 31), null, List.of(),
                Map.of("claims", List.of(
                        Map.of("id", "c1", "text", "감가상각비 증가", "verdict", "충분", "evidence", List.of(
                                Map.of("cite", "[SKT_2026Q1_is#r3c1]", "publishedDate", "2026-03-10"),
                                Map.of("cite", "[doc:41]"))),
                        Map.of("id", "c2", "verdict", "충분", "evidence", List.of()))));

        Map<String, Object> result = PythonAiClientStub.fakePredictionResult(request);

        assertThat(result).containsEntry("schemaVersion", 1);
        List<Map<String, Object>> questions = (List<Map<String, Object>>) result.get("questions");
        assertThat(questions).singleElement().satisfies(q ->
                assertThat(q.get("cite")).isEqualTo(List.of("[SKT_2026Q1_is#r3c1]", "[doc:41]")));
        assertThat((List<Map<String, Object>>) result.get("assumptions")).singleElement().satisfies(a -> {
            assertThat(a.get("cite")).isEqualTo("[SKT_2026Q1_is#r3c1]");
            assertThat(a.get("publishedDate")).isEqualTo("2026-03-10");
        });
    }
}
