package com.telescope.research.infra.python;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpMethod;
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
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.content;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.header;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withResourceNotFound;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withServerError;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withStatus;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

/**
 * ai/server 호출 규약(경로, 헤더, 요청 본문, 응답 변환, 오류 구분). 실제 ai/server 대신
 * {@link MockRestServiceServer}로 응답을 흉내 낸다. 타임아웃은 로컬 확인으로 본다.
 */
class PythonAiClientHttpTest {

    private static final String BASE = "http://ai-server:8000";
    private static final String KEY = "test-key";

    MockRestServiceServer server;
    PythonAiClientHttp client;

    @BeforeEach
    void setUp() {
        PythonAiClientProperties props = new PythonAiClientProperties(
                "http", BASE, BASE, KEY, Duration.ofSeconds(2), Duration.ofSeconds(5), Duration.ofSeconds(3));
        RestClient.Builder builder = PythonAiClientConfig.builder(props.baseUrl(), props, props.startReadTimeout());
        server = MockRestServiceServer.bindTo(builder).build();
        RestClient restClient = builder.build();
        // 에이전트·ingest 모두 같은 mock으로 둔다(이 테스트는 호출 형식만 본다). 종류별 주소 분기는 getJobStatus에 JobType으로 전달한다
        client = new PythonAiClientHttp(restClient, restClient, restClient, restClient);
    }

    @Test
    void 자료_준비_시작은_경로_헤더_본문을_규약대로_보내고_jobId를_돌려준다() {
        server.expect(requestTo(BASE + "/internal/v1/jobs/document-preparation"))
                .andExpect(method(HttpMethod.POST))
                .andExpect(header("X-Internal-Api-Key", KEY))
                .andExpect(content().json("""
                        {"documentId":"1","documentVersionId":"2","fileStorageKey":"abc.pdf",
                         "title":"예산서","publishedDate":"2026-03-02"}""", JsonCompareMode.STRICT))
                .andRespond(withStatus(HttpStatus.ACCEPTED).contentType(MediaType.APPLICATION_JSON)
                        .body("{\"jobId\":\"job-1\"}"));

        JobStartResponse started = client.startDocumentPreparation(new DocumentPreparationRequest(
                "1", "2", "abc.pdf", "예산서", LocalDate.of(2026, 3, 2)));

        assertThat(started.jobId()).isEqualTo("job-1");
        server.verify();
    }

    @Test
    void 적재_시작은_비교_기준_판과_다시_만들기_여부를_보낸다() {
        server.expect(requestTo(BASE + "/internal/v1/jobs/data-sync"))
                .andExpect(method(HttpMethod.POST))
                .andExpect(content().json("""
                        {"dataSyncRunId":"7","corpCodes":["00159023"],"start":"2021-12-07","end":"2026-12-07",
                         "activeVersion":{"dataVersionId":3,"duckdbPath":"duckdb/finance-5.duckdb",
                                          "stageFingerprints":{"financials":"f1"}},
                         "force":false,"companies":[]}""", JsonCompareMode.STRICT))
                .andRespond(withStatus(HttpStatus.ACCEPTED).contentType(MediaType.APPLICATION_JSON)
                        .body("{\"jobId\":\"job-7\"}"));
        server.expect(requestTo(BASE + "/internal/v1/jobs/data-sync"))
                .andExpect(content().json("""
                        {"dataSyncRunId":"8","activeVersion":null,"force":true}"""))
                .andRespond(withStatus(HttpStatus.ACCEPTED).contentType(MediaType.APPLICATION_JSON)
                        .body("{\"jobId\":\"job-8\"}"));

        LocalDate start = LocalDate.of(2021, 12, 7), end = LocalDate.of(2026, 12, 7);
        assertThat(client.startDataSync(new DataSyncRequest("7", List.of("00159023"), start, end,
                new DataSyncRequest.ActiveVersion(3L, "duckdb/finance-5.duckdb", Map.of("financials", "f1")), false))
                .jobId()).isEqualTo("job-7");
        assertThat(client.startDataSync(new DataSyncRequest("8", List.of("00159023"), start, end, null, true))
                .jobId()).isEqualTo("job-8");
        server.verify();
    }

    @Test
    void 적재_시작은_대상_회사_목록을_함께_보낸다() {
        // #902: 이름·종목코드·뉴스 검색어. 비상장은 종목코드 null
        server.expect(requestTo(BASE + "/internal/v1/jobs/data-sync"))
                .andExpect(content().json("""
                        {"corpCodes":["00159023","00243988"],
                         "companies":[{"corpCode":"00159023","shortName":"SKT","name":"SK텔레콤","stockCode":"017670",
                                       "newsQueries":["SK텔레콤"]},
                                      {"corpCode":"00243988","shortName":"SKB","name":"SK브로드밴드","stockCode":null,
                                       "newsQueries":["SK브로드밴드"]}]}"""))
                .andRespond(withStatus(HttpStatus.ACCEPTED).contentType(MediaType.APPLICATION_JSON)
                        .body("{\"jobId\":\"job-9\"}"));

        LocalDate start = LocalDate.of(2021, 12, 7), end = LocalDate.of(2026, 12, 7);
        assertThat(client.startDataSync(new DataSyncRequest("9", List.of("00159023", "00243988"), start, end, null, false,
                List.of(new DataSyncRequest.Company("00159023", "SKT", "SK텔레콤", "017670", List.of("SK텔레콤")),
                        new DataSyncRequest.Company("00243988", "SKB", "SK브로드밴드", null, List.of("SK브로드밴드")))))
                .jobId()).isEqualTo("job-9");
        server.verify();
    }

    @Test
    void 분석_시작은_기준_시점을_날짜_문자열로_보낸다() {
        server.expect(requestTo(BASE + "/internal/v1/jobs/analysis"))
                .andExpect(content().json("""
                        {"analysisRunId":"run-1","asOfDate":"2026-06-30","userInput":"설비투자 위주로",
                         "dataVersion":{"id":3,"duckdbPath":"duckdb/finance-7.duckdb","embed":"m@c1"},
                         "allowedDocuments":[
                           {"documentId":"d1","documentVersionId":"v1","role":"EVIDENCE","company":"SKT","publishedDate":"2026-05-10",
                            "docVersion":"dart:20260510000001@a1b2c3d4e5f6"},
                           {"documentId":"d2","documentVersionId":"v2","role":"BUDGET","company":null,"publishedDate":"2026-06-01",
                            "docVersion":null}],
                         "canvas":{"canvasId":5,"lastSeq":12,"quarter":"2026년 2분기",
                                   "cards":[{"id":"c1","type":"memo"}],"links":[]}}""", JsonCompareMode.STRICT))
                .andRespond(withStatus(HttpStatus.ACCEPTED).contentType(MediaType.APPLICATION_JSON)
                        .body("{\"jobId\":\"job-2\"}"));

        JobStartResponse started = client.startAnalysis(
                analysis());

        assertThat(started.jobId()).isEqualTo("job-2");
        server.verify();
    }

    @Test
    void 예측_시작은_예측_경로로_보낸다() {
        server.expect(requestTo(BASE + "/internal/v1/jobs/prediction"))
                .andExpect(content().json("""
                        {"predictionRunId":"pred-1","analysisRunId":"run-1","asOfDate":"2026-06-30",
                         "dataVersion":null,"allowedDocuments":[],
                         "review":{"overall":{"verdict":"보통"}}}""", JsonCompareMode.STRICT))
                .andRespond(withStatus(HttpStatus.ACCEPTED).contentType(MediaType.APPLICATION_JSON)
                        .body("{\"jobId\":\"job-3\"}"));

        assertThat(client.startPrediction(prediction()).jobId())
                .isEqualTo("job-3");
    }

    @Test
    void 카드_구성_시작은_카드_구성_경로로_문장과_범위를_보낸다() {
        server.expect(requestTo(BASE + "/internal/v1/jobs/card-plan"))
                .andExpect(method(HttpMethod.POST))
                .andExpect(header("X-Internal-Api-Key", KEY))
                .andExpect(content().json("""
                        {"cardPlanRunId":"plan-1","asOfDate":"2026-03-31","prompt":"SKT 해킹 사태",
                         "dataVersion":null,"allowedDocuments":[],
                         "canvas":{"canvasId":5,"lastSeq":12,"quarter":"2026년 1분기",
                                   "cards":[{"id":"c1","type":"memo"}],"links":[]}}""", JsonCompareMode.STRICT))
                .andRespond(withStatus(HttpStatus.ACCEPTED).contentType(MediaType.APPLICATION_JSON)
                        .body("{\"jobId\":\"job-5\"}"));

        assertThat(client.startCardPlan(new CardPlanRequest("plan-1", LocalDate.of(2026, 3, 31), "SKT 해킹 사태", null,
                List.of(), new AnalysisRequest.CanvasSnapshot(5L, 12L, "2026년 1분기",
                        List.of(Map.of("id", "c1", "type", "memo")), List.of()))).jobId())
                .isEqualTo("job-5");
        server.verify();
    }

    @Test
    void 미등록_작업의_501은_시작_실패로_알린다() {
        server.expect(requestTo(BASE + "/internal/v1/jobs/analysis"))
                .andRespond(withStatus(HttpStatus.NOT_IMPLEMENTED).contentType(MediaType.APPLICATION_JSON)
                        .body("{\"detail\":\"아직 지원하지 않는 작업입니다.\"}"));

        assertThatThrownBy(() -> client.startAnalysis(
                analysis()))
                .isInstanceOf(AiCallRejectedException.class)
                .hasMessage("ai 서비스가 아직 지원하지 않는 작업입니다.");
    }

    @Test
    void 시작_호출의_그_밖의_오류는_본문을_노출하지_않고_시작_실패로_알린다() {
        server.expect(requestTo(BASE + "/internal/v1/jobs/prediction"))
                .andRespond(withStatus(HttpStatus.UNPROCESSABLE_CONTENT).contentType(MediaType.APPLICATION_JSON)
                        .body("{\"detail\":[{\"loc\":[\"body\",\"asOfDate\"]}]}"));

        assertThatThrownBy(() -> client.startPrediction(prediction()))
                .isInstanceOf(AiCallRejectedException.class)
                .hasMessage("ai 서비스가 작업 시작을 거절했습니다.");
    }

    @Test
    void 시작_응답에_jobId가_없으면_실패로_본다() {
        server.expect(requestTo(BASE + "/internal/v1/jobs/prediction"))
                .andRespond(withStatus(HttpStatus.ACCEPTED).contentType(MediaType.APPLICATION_JSON).body("{}"));

        assertThatThrownBy(() -> client.startPrediction(prediction()))
                .isInstanceOf(AiCallFailedException.class)
                .isNotInstanceOf(AiCallRejectedException.class);  // 접수됐는지 알 수 없는 실패
    }

    @Test
    void 상태_조회는_상태와_결과를_변환한다() {
        server.expect(requestTo(BASE + "/internal/v1/jobs/job-1"))
                .andExpect(method(HttpMethod.GET))
                .andExpect(header("X-Internal-Api-Key", KEY))
                .andRespond(withSuccess("""
                        {"jobId":"job-1","status":"SUCCEEDED","result":{"summary":"요약"},"errorMessage":null}""",
                        MediaType.APPLICATION_JSON));

        JobStatusResponse status = client.getJobStatus(com.telescope.research.job.entity.JobType.ANALYSIS, "job-1");

        assertThat(status.status()).isEqualTo(AiJobStatus.SUCCEEDED);
        assertThat(status.result()).isEqualTo(Map.of("summary", "요약"));
        assertThat(status.errorMessage()).isNull();
        // 시각을 주지 않는 예전 ai 응답도 그대로 읽는다(#580)
        assertThat(status.startedAt()).isNull();
        assertThat(status.finishedAt()).isNull();
    }

    @Test
    void 상태_조회는_ai가_실제로_시작_종료한_시각을_시간대와_함께_읽는다() {
        // job-shell(pydantic)이 내는 모양: UTC, 마이크로초, Z 표기
        server.expect(requestTo(BASE + "/internal/v1/jobs/job-1"))
                .andRespond(withSuccess("""
                        {"jobId":"job-1","status":"SUCCEEDED","result":{},"errorMessage":null,
                         "startedAt":"2026-12-08T01:06:42.831708Z","finishedAt":"2026-12-08T01:06:42.834547Z"}""",
                        MediaType.APPLICATION_JSON));

        JobStatusResponse status = client.getJobStatus(com.telescope.research.job.entity.JobType.CARD_PLAN, "job-1");

        assertThat(status.startedAt()).isEqualTo(java.time.OffsetDateTime.parse("2026-12-08T01:06:42.831708Z"));
        assertThat(status.finishedAt().toInstant()).isEqualTo(java.time.Instant.parse("2026-12-08T01:06:42.834547Z"));
    }

    @Test
    void 상태_조회는_모르는_필드가_더_와도_읽는다() {
        // ai가 먼저 배포돼 응답에 필드가 늘어도 backend가 상태를 읽을 수 있어야 한다(배포 순서, #580)
        server.expect(requestTo(BASE + "/internal/v1/jobs/job-1"))
                .andRespond(withSuccess("""
                        {"jobId":"job-1","status":"RUNNING","result":null,"errorMessage":null,"progress":40}""",
                        MediaType.APPLICATION_JSON));

        assertThat(client.getJobStatus(com.telescope.research.job.entity.JobType.ANALYSIS, "job-1").status())
                .isEqualTo(AiJobStatus.RUNNING);
    }

    @Test
    void 실패한_작업은_사유를_그대로_돌려준다() {
        server.expect(requestTo(BASE + "/internal/v1/jobs/job-1"))
                .andRespond(withSuccess("""
                        {"jobId":"job-1","status":"FAILED","result":null,"errorMessage":"원본 파일을 찾을 수 없습니다."}""",
                        MediaType.APPLICATION_JSON));

        JobStatusResponse status = client.getJobStatus(com.telescope.research.job.entity.JobType.ANALYSIS, "job-1");

        assertThat(status.status()).isEqualTo(AiJobStatus.FAILED);
        assertThat(status.errorMessage()).isEqualTo("원본 파일을 찾을 수 없습니다.");
    }

    @Test
    void 상태_조회의_404만_없는_작업으로_본다() {
        server.expect(requestTo(BASE + "/internal/v1/jobs/missing")).andRespond(withResourceNotFound());

        assertThatThrownBy(() -> client.getJobStatus(com.telescope.research.job.entity.JobType.ANALYSIS, "missing")).isInstanceOf(AiJobNotFoundException.class);
    }

    @Test
    void 상태_조회의_5xx는_없는_작업이_아니라_일시_오류로_본다() {
        server.expect(requestTo(BASE + "/internal/v1/jobs/job-1")).andRespond(withServerError());

        assertThatThrownBy(() -> client.getJobStatus(com.telescope.research.job.entity.JobType.ANALYSIS, "job-1"))
                .isInstanceOf(AiCallFailedException.class)
                .isNotInstanceOf(AiJobNotFoundException.class);
    }

    /** 계약 2.14 예시 모양의 분석 요청. 공용 근거자료(내용 버전 있음)·업로드 예산서 각 1개, 활성 판 있음. */
    private static AnalysisRequest analysis() {
        return new AnalysisRequest("run-1", LocalDate.of(2026, 6, 30), "설비투자 위주로",
                new DataVersionRef(3L, "duckdb/finance-7.duckdb", "m@c1"),
                List.of(new AllowedDocument("d1", "v1", AllowedDocument.Role.EVIDENCE, "SKT", LocalDate.of(2026, 5, 10),
                                "dart:20260510000001@a1b2c3d4e5f6"),
                        new AllowedDocument("d2", "v2", AllowedDocument.Role.BUDGET, null, LocalDate.of(2026, 6, 1), null)),
                new AnalysisRequest.CanvasSnapshot(5L, 12L, "2026년 2분기",
                        List.of(Map.of("id", "c1", "type", "memo")), List.of()));
    }

    /** 활성 판·허용 문서 없이 검토 결과만 싣는 예측 요청. */
    private static PredictionRequest prediction() {
        return new PredictionRequest("pred-1", "run-1", LocalDate.of(2026, 6, 30), null, List.of(),
                Map.of("overall", Map.of("verdict", "보통")));
    }
}
