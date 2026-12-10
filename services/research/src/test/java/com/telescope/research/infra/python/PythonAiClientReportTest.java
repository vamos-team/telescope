package com.telescope.research.infra.python;

import com.telescope.research.job.entity.JobType;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.test.json.JsonCompareMode;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;

import java.time.Duration;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.content;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withStatus;

/** 보고서 생성(#830, ai-contract 2.21) 호출 규약과 가짜 결과. */
class PythonAiClientReportTest {

    private static final String BASE = "http://ai-server:8000";

    static ReportRequest request() {
        List<Map<String, Object>> cards = List.of(
                Map.of("id", "m1", "kind", "memo", "text", "SKT 영업이익\n둘째 줄"),
                Map.of("id", "t1", "kind", "table", "tableId", "T", "rows", List.of(1), "cols", List.of(0)));
        return new ReportRequest("11", LocalDate.of(2026, 3, 31), null, List.of(),
                new AnalysisRequest.CanvasSnapshot(5L, 9L, "2026년 1분기", cards, List.of()),
                List.of("m1", "t1"), "SKT 영업이익");
    }

    @Test
    void 보고서_시작은_보고서_경로로_판_없이_묶음을_보낸다() {
        PythonAiClientProperties props = new PythonAiClientProperties(
                "http", BASE, BASE, "k", Duration.ofSeconds(2), Duration.ofSeconds(5), Duration.ofSeconds(3));
        RestClient.Builder builder = PythonAiClientConfig.builder(props.baseUrl(), props, props.startReadTimeout());
        MockRestServiceServer server = MockRestServiceServer.bindTo(builder).build();
        RestClient rest = builder.build();
        PythonAiClientHttp client = new PythonAiClientHttp(rest, rest, rest, rest);
        server.expect(requestTo(BASE + "/internal/v1/jobs/report"))
                .andExpect(content().json("""
                        {"reportRunId":"11","asOfDate":"2026-03-31","dataVersion":null,"allowedDocuments":[],
                         "bundleCardIds":["m1","t1"],"bundleName":"SKT 영업이익"}""", JsonCompareMode.LENIENT))
                .andRespond(withStatus(HttpStatus.ACCEPTED).contentType(MediaType.APPLICATION_JSON)
                        .body("{\"jobId\":\"job-9\"}"));

        assertThat(client.startReport(request()).jobId()).isEqualTo("job-9");
        server.verify();
    }

    @Test
    @SuppressWarnings("unchecked")
    void 가짜_보고서는_첫_메모_첫_줄을_제목으로_글_블록_하나를_담는다() {
        Map<String, Object> result = PythonAiClientStub.fakeReportResult(request());

        assertThat(result.get("schemaVersion")).isEqualTo(1);
        Map<String, Object> report = (Map<String, Object>) result.get("report");
        assertThat(report.get("title")).isEqualTo("SKT 영업이익");
        assertThat(report.get("bundle")).isEqualTo(Map.of("name", "SKT 영업이익", "cardIds", List.of("m1", "t1"),
                "memoCardIds", List.of("m1")));
        List<Map<String, Object>> sections = (List<Map<String, Object>>) report.get("sections");
        assertThat(sections).hasSize(1);
        assertThat((List<Map<String, Object>>) sections.get(0).get("blocks")).extracting(b -> b.get("type"))
                .containsExactly("text");
        assertThat((Map<String, Object>) result.get("meta")).containsEntry("warnings",
                List.of(PythonAiClientStub.FAKE_NOTICE));
    }

    @Test
    void 보고서_작업은_에이전트가_맡는다() throws InterruptedException {
        PythonAiClientStub stub = new PythonAiClientStub();
        String jobId = stub.startReport(request()).jobId();
        JobStatusResponse status = stub.getJobStatus(JobType.REPORT, jobId);
        for (int i = 0; i < 40 && status.status() != AiJobStatus.SUCCEEDED; i++) {
            Thread.sleep(100);
            status = stub.getJobStatus(JobType.REPORT, jobId);
        }
        assertThat(((Map<?, ?>) status.result()).keySet()).map(Object::toString)
                .contains("schemaVersion", "report", "meta");
    }
}
