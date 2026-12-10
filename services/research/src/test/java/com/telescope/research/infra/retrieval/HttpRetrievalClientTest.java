package com.telescope.research.infra.retrieval;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.web.RequestIdFilter;
import com.telescope.research.dashboard.dto.ChartRequest;
import com.telescope.research.document.dto.NewsDocumentResponse;
import com.telescope.research.filing.dto.FilingNoteQuery;
import com.telescope.research.filing.dto.FilingNoteTable;
import com.telescope.research.filing.dto.TableGoneResponse;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.slf4j.MDC;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatusCode;
import org.springframework.http.MediaType;
import org.springframework.test.json.JsonCompareMode;
import org.springframework.test.web.client.ExpectedCount;
import org.springframework.test.web.client.MockRestServiceServer;

import java.math.BigDecimal;
import java.net.SocketTimeoutException;
import java.time.Duration;
import java.time.LocalDate;
import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

import static com.telescope.research.infra.retrieval.RetrievalFixtures.*;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.*;
import static org.springframework.test.web.client.response.MockRestResponseCreators.*;

class HttpRetrievalClientTest {
    private final org.springframework.web.client.RestClient.Builder builder = RetrievalClientConfig.builder(
            new RetrievalClientProperties("http", "http://retrieval", "test-key", Duration.ofSeconds(2), Duration.ofSeconds(60),
                    50, Duration.ofSeconds(2)));
    private final MockRestServiceServer server = MockRestServiceServer.bindTo(builder).build();
    private final HttpRetrievalClient client = new HttpRetrievalClient(builder.build(), 50, Duration.ofSeconds(2));

    @AfterEach
    void verifyRequests() {
        MDC.clear();
        server.verify();
    }

    @Test
    void 내부키와_요청번호_판을_전달하고_표의_값과_확장필드를_보존한다() {
        MDC.put(RequestIdFilter.MDC_KEY, "request-266");
        server.expect(requestTo("http://retrieval/internal/v1/filings/tables/" + TABLE_ID.replace(":", "%3A")))
                .andExpect(method(HttpMethod.POST)).andExpect(header("X-Internal-Api-Key", "test-key"))
                .andExpect(header(RequestIdFilter.HEADER, "request-266"))
                .andExpect(content().json("""
                        {"dataVersion":{"id":3,"duckdbPath":"duckdb/finance-7.duckdb"}}
                        """))
                .andRespond(withSuccess(TABLE, MediaType.APPLICATION_JSON));
        var table = client.table(VERSION, TABLE_ID);
        assertThat(table.rows().getFirst().values()).containsExactly(new BigDecimal("-123456789.125"), null);
        assertThat(table.rows().getFirst().acodes()).containsExactly("ifrs-full_Assets", null);
        assertThat(table.rows().getFirst().rowKey()).isEqualTo("ifrs-full_Assets");
        assertThat(table.rows().getFirst().negated()).isTrue();
        assertThat(table.dataset().version()).isEqualTo("loader-1");
        assertThat(table.dataset().dataVersionId()).isEqualTo(3L);
    }

    @Test
    void 주석_번호로_찾은_표를_모두_돌려준다() {
        server.expect(requestTo("http://retrieval/internal/v1/filings/notes"))
                .andExpect(content().json("""
                        {"dataVersion":{"id":3,"duckdbPath":"duckdb/finance-7.duckdb"},
                         "rceptNo":"20260318000001","noteNo":"15-1","basis":"연결"}
                        """, JsonCompareMode.STRICT))
                .andRespond(withSuccess("""
                        {"data":[{"tableId":"20260318000001:D822100","title":"유형자산","noteNo":"15-1","basis":"연결"},
                                 {"tableId":"20260318000001:U801500","title":"유형자산 - 담보","noteNo":"15-1","basis":"연결"}],
                         "dataset":{"dataVersionId":3}}
                        """, MediaType.APPLICATION_JSON));
        assertThat(client.noteTables(VERSION, new FilingNoteQuery("20260318000001", "15-1", "연결")))
                .extracting(FilingNoteTable::tableId).containsExactly("20260318000001:D822100", "20260318000001:U801500");
    }

    @Test
    void 원문_단위를_읽고_없는_단위는_없음으로_바꾼다() {
        server.expect(requestTo("http://retrieval/internal/v1/documents/unit"))
                .andExpect(content().json("{\"docVersion\":\"dart:1@a\",\"unitId\":\"s2\"}", JsonCompareMode.STRICT))
                .andRespond(withSuccess("{\"unitId\":\"s2\",\"title\":\"개요\",\"page\":null,\"text\":\"본문\",\"tableIds\":[]}",
                        MediaType.APPLICATION_JSON));
        server.expect(requestTo("http://retrieval/internal/v1/documents/unit"))
                .andRespond(withStatus(HttpStatusCode.valueOf(404)).contentType(MediaType.APPLICATION_JSON)
                        .body("{\"code\":\"UNIT_NOT_FOUND\",\"message\":\"\"}"));
        assertThat(client.documentUnit("dart:1@a", "s2").text()).isEqualTo("본문");
        assertThatThrownBy(() -> client.documentUnit("dart:1@a", "s9"))
                .extracting("errorCode").isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
    }

    @Test
    void 조회_서버에_주석_조회가_아직_없으면_빈_목록으로_바꾸지_않는다() {
        server.expect(requestTo("http://retrieval/internal/v1/filings/notes"))
                .andRespond(withStatus(HttpStatusCode.valueOf(404)).contentType(MediaType.APPLICATION_JSON).body("{\"detail\":\"Not Found\"}"));
        assertThatThrownBy(() -> client.noteTables(VERSION, new FilingNoteQuery("20260318000001", "12", "연결")))
                .extracting("errorCode").isEqualTo(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }

    @Test
    void 동시_요청이_가득_차면_부르지_않고_거절하고_끝난_자리는_다시_쓴다() throws Exception {
        CountDownLatch started = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        respondAfter(2, started, release);
        HttpRetrievalClient limited = new HttpRetrievalClient(builder.build(), 1, Duration.ofMillis(50));
        CompletableFuture<Void> first = CompletableFuture.runAsync(() -> searchFails(limited));
        try {
            assertThat(started.await(5, TimeUnit.SECONDS)).isTrue();
            searchFails(limited);
        } finally {
            release.countDown();
        }
        first.get(5, TimeUnit.SECONDS);

        searchFails(limited);
    }

    @Test
    void 기다리는_요청이_가득_차면_기다리지_않고_바로_거절한다() throws Exception {
        CountDownLatch started = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        respondAfter(2, started, release);
        HttpRetrievalClient limited = new HttpRetrievalClient(builder.build(), 1, Duration.ofSeconds(30));
        CompletableFuture<Void> running = CompletableFuture.runAsync(() -> searchFails(limited));
        Thread waiting = new Thread(() -> searchFails(limited));
        try {
            assertThat(started.await(5, TimeUnit.SECONDS)).isTrue();
            waiting.start();
            for (int i = 0; i < 500 && waiting.getState() != Thread.State.TIMED_WAITING; i++) {
                Thread.sleep(10);
            }
            assertThat(waiting.getState()).isEqualTo(Thread.State.TIMED_WAITING);

            CompletableFuture.runAsync(() -> searchFails(limited)).get(5, TimeUnit.SECONDS);
        } finally {
            release.countDown();
        }
        running.get(5, TimeUnit.SECONDS);
        waiting.join(5_000);
        assertThat(waiting.isAlive()).isFalse();
    }

    /** 검색 요청을 정해진 횟수만큼 받고, release가 풀릴 때까지 잡아 둔 뒤 실패로 답한다. 실패한 요청도 자리를 돌려줘야 한다. */
    private void respondAfter(int times, CountDownLatch started, CountDownLatch release) {
        server.expect(ExpectedCount.times(times), requestTo("http://retrieval/internal/v1/filings/search")).andRespond(request -> {
            started.countDown();
            try {
                assertThat(release.await(5, TimeUnit.SECONDS)).isTrue();
            } catch (InterruptedException e) {
                throw new IllegalStateException(e);
            }
            return withServerError().createResponse(request);
        });
    }

    private static void searchFails(HttpRetrievalClient client) {
        assertThatThrownBy(() -> client.search(VERSION, "자산")).extracting("errorCode").isEqualTo(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }

    @Test
    void 검색은_내부목록을_꺼내_돌려준다() {
        server.expect(requestTo("http://retrieval/internal/v1/filings/search"))
                .andExpect(content().json("""
                        {"dataVersion":{"id":3,"duckdbPath":"duckdb/finance-7.duckdb"},"q":"자산","limit":20}
                        """))
                .andRespond(withSuccess(SEARCH, MediaType.APPLICATION_JSON));
        assertThat(client.search(VERSION, "자산")).singleElement()
                .satisfies(item -> assertThat(item.hits().getFirst().r()).isZero());
    }

    @Test
    void 지표_기간은_from_to로_보내고_계산원본과_누락사유를_보존한다() {
        server.expect(requestTo("http://retrieval/internal/v1/financials/metrics"))
                .andExpect(method(HttpMethod.POST))
                .andExpect(content().json("""
                        {"dataVersion":{"id":3,"duckdbPath":"duckdb/finance-7.duckdb"},
                         "companies":["SKT","KT","LGU+"],"metrics":["rev"],"from":"2025Q1","to":"2025"}
                        """))
                .andRespond(withSuccess(METRICS, MediaType.APPLICATION_JSON));
        var result = client.metrics(VERSION, List.of("SKT", "KT", "LGU+"), List.of("rev"), "2025Q1", "2025");
        assertThat(result.values().getFirst().value()).isEqualByComparingTo("4328672000000");
        assertThat(result.values().getFirst().derived().inputs()).hasSize(2);
        assertThat(result.values().getFirst().tableId()).isNull();
        assertThat(result.missing().getFirst().reason()).isEqualTo("not_in_xbrl");
    }

    @Test
    void 차트는_기본값을_채워_보내고_null점과_근거를_보존한다() {
        server.expect(requestTo("http://retrieval/internal/v1/viz/chart"))
                .andExpect(method(HttpMethod.POST))
                .andExpect(content().json("""
                        {"dataVersion":{"id":3,"duckdbPath":"duckdb/finance-7.duckdb"},
                         "kind":"perf_combo","company":"SKT","period":"y","basis":"consolidated","unit":"eok"}
                        """, JsonCompareMode.STRICT))
                .andRespond(withSuccess(CHART, MediaType.APPLICATION_JSON));
        var chart = client.chart(VERSION, null, new ChartRequest("perf_combo", "SKT", null, null, null));
        var points = chart.series().getFirst().points();
        assertThat(points.getFirst().value()).isNull();
        assertThat(points.get(1).value()).isEqualByComparingTo("170992.13");
        assertThat(points.get(1).cites()).containsExactly("[20260318000001:D320000#r0c0]");
        assertThat(points.get(1).citesComplete()).isFalse();
        assertThat(chart.missingCount()).isEqualTo(1);
        assertThat(chart.dataset().dataVersionId()).isEqualTo(3L);
    }

    @Test
    void 분석_당시_차트는_기준_시점을_날짜_문자열로_보낸다() {
        server.expect(requestTo("http://retrieval/internal/v1/viz/chart"))
                .andExpect(content().json("""
                        {"dataVersion":{"id":3,"duckdbPath":"duckdb/finance-7.duckdb"},"asOfDate":"2025-09-30",
                         "kind":"perf_combo","company":"SKT","period":"y","basis":"consolidated","unit":"eok"}
                        """, JsonCompareMode.STRICT))
                .andRespond(withSuccess(CHART, MediaType.APPLICATION_JSON));
        assertThat(client.chart(VERSION, LocalDate.of(2025, 9, 30),
                new ChartRequest("perf_combo", "SKT", null, null, null, 42L)).kind()).isEqualTo("perf_combo");
    }

    @Test
    void 판_파일이_없으면_구분되는_예외지만_코드는_F002다() {
        server.expect(requestTo("http://retrieval/internal/v1/viz/chart"))
                .andRespond(withStatus(HttpStatusCode.valueOf(422)).contentType(MediaType.APPLICATION_JSON)
                        .body("{\"code\":\"DATA_VERSION_NOT_FOUND\",\"message\":\"판 파일이 없습니다.\"}"));
        assertThatThrownBy(() -> client.chart(VERSION, LocalDate.of(2025, 9, 30),
                new ChartRequest("kpis", "SKT", null, null, null, 42L)))
                .isInstanceOf(RetrievalVersionNotFoundException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }

    @Test
    void 회사없이_부르는_동종사_차트는_company를_null로_보낸다() {
        server.expect(requestTo("http://retrieval/internal/v1/viz/chart"))
                .andExpect(content().json("""
                        {"kind":"peer_opm","company":null,"period":"q","basis":"consolidated","unit":"bil"}
                        """))
                .andRespond(withSuccess(CHART.replace("perf_combo", "peer_opm"), MediaType.APPLICATION_JSON));
        assertThat(client.chart(VERSION, null, new ChartRequest("peer_opm", null, "q", null, "bil")).kind()).isEqualTo("peer_opm");
    }

    @Test
    void 차트의_잘못된_인자는_입력오류다() {
        server.expect(requestTo("http://retrieval/internal/v1/viz/chart"))
                .andRespond(withStatus(HttpStatusCode.valueOf(422)).contentType(MediaType.APPLICATION_JSON)
                        .body("{\"code\":\"INVALID_QUERY\",\"message\":\"kpis는 회사(company)가 필요합니다.\"}"));
        assertThatThrownBy(() -> client.chart(VERSION, null, new ChartRequest("kpis", "SKT", null, null, null)))
                .extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT);
    }

    @ParameterizedTest
    @ValueSource(strings = {"\"dataVersionId\":3}->\"dataVersionId\":4}", "\"labels\":[\"2024\",\"2025\"]->\"labels\":[\"2025\"]",
            "\"kind\":\"perf_combo\"->\"kind\":\"kpis\"", "\"series\":[->\"x\":[", "\"cites\":[]->\"cites\":null",
            "\"specVersion\":1->\"specVersion\":2", "\"specVersion\":1,->", "\"title\":\"SKT 실적\"->\"title\":null",
            "\"format\":\"amount\"->\"format\":null", "\"companies\":[\"SKT\"],->", ",\"citesComplete\":true->"})
    void 차트_모양이_틀리거나_다른_판이면_조회불가다(String change) {
        String[] fromTo = change.split("->", -1);
        server.expect(requestTo("http://retrieval/internal/v1/viz/chart"))
                .andRespond(withSuccess(CHART.replace(fromTo[0], fromTo[1]), MediaType.APPLICATION_JSON));
        assertThatThrownBy(() -> client.chart(VERSION, null, new ChartRequest("perf_combo", "SKT", null, null, null)))
                .extracting("errorCode").isEqualTo(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }

    @ParameterizedTest
    @CsvSource({"404,TABLE_NOT_FOUND,RESOURCE_NOT_FOUND", "422,INVALID_QUERY,INVALID_INPUT",
            "422,DATA_VERSION_NOT_FOUND,FINANCIAL_DATA_UNAVAILABLE", "422,INVALID_DATA_VERSION,INTERNAL_SERVER_ERROR",
            "401,BAD_KEY,INTERNAL_SERVER_ERROR", "403,FORBIDDEN,INTERNAL_SERVER_ERROR",
            "500,INTERNAL,FINANCIAL_DATA_UNAVAILABLE", "404,UNKNOWN,FINANCIAL_DATA_UNAVAILABLE",
            "410,UNKNOWN,FINANCIAL_DATA_UNAVAILABLE"})
    void 코드와_상태를_함께_보고_내부_문구를_감춘다(int status, String code, String expected) {
        server.expect(requestTo("http://retrieval/internal/v1/filings/tables/" + TABLE_ID.replace(":", "%3A")))
                .andRespond(withStatus(HttpStatusCode.valueOf(status)).contentType(MediaType.APPLICATION_JSON)
                        .body("{\"code\":\"" + code + "\",\"message\":\"/private/internal-path\"}"));
        assertThatThrownBy(() -> client.table(VERSION, TABLE_ID)).isInstanceOf(BusinessException.class)
                .hasMessageNotContaining("internal-path")
                .extracting("errorCode").isEqualTo(ErrorCode.valueOf(expected));
    }

    @ParameterizedTest
    @ValueSource(strings = {"\"20260401000001:D210000\"", "\"20260401000001:U800100\"", "null"})
    void 정정본_표가_없으면_null이고_있으면_표번호를_보존한다(String replacement) {
        server.expect(requestTo("http://retrieval/internal/v1/filings/tables/" + TABLE_ID.replace(":", "%3A")))
                .andRespond(withStatus(HttpStatusCode.valueOf(410)).contentType(MediaType.APPLICATION_JSON)
                        .body("{\"code\":\"TABLE_GONE\",\"supersededBy\":" + replacement + "}"));
        assertThatThrownBy(() -> client.table(VERSION, TABLE_ID)).isInstanceOfSatisfying(BusinessException.class, e -> {
            assertThat(e.getErrorCode()).isEqualTo(ErrorCode.FILING_TABLE_GONE);
            assertThat(e.getData()).isEqualTo(new TableGoneResponse(TABLE_ID,
                    replacement.equals("null") ? null : replacement.replace("\"", "")));
        });
    }

    @ParameterizedTest
    @ValueSource(strings = {"", "null", "{}", "not-json"})
    void 빈_응답이나_틀린_계약은_빈_검색결과로_바꾸지_않는다(String body) {
        server.expect(requestTo("http://retrieval/internal/v1/filings/search"))
                .andRespond(withSuccess(body, MediaType.APPLICATION_JSON));
        assertThatThrownBy(() -> client.search(VERSION, "자산"))
                .extracting("errorCode").isEqualTo(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }

    @Test
    void 다른_판의_응답은_거절한다() {
        server.expect(requestTo("http://retrieval/internal/v1/filings/search"))
                .andRespond(withSuccess(SEARCH.replace("dataVersionId\":3", "dataVersionId\":4"), MediaType.APPLICATION_JSON));
        assertThatThrownBy(() -> client.search(VERSION, "자산"))
                .extracting("errorCode").isEqualTo(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }

    @Test
    void 시간초과는_조회불가로_알리고_다른_판이나_Stub으로_대신_읽지_않는다() {
        server.expect(requestTo("http://retrieval/internal/v1/filings/search"))
                .andRespond(withException(new SocketTimeoutException("private-address")));
        assertThatThrownBy(() -> client.search(VERSION, "자산")).hasMessageNotContaining("private-address")
                .extracting("errorCode").isEqualTo(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }

    @Test
    void 계정_키_목록은_GET으로_받아_그대로_돌려준다() {
        server.expect(requestTo("http://retrieval/internal/v1/financials/metrics/keys"))
                .andExpect(method(HttpMethod.GET)).andExpect(header("X-Internal-Api-Key", "test-key"))
                .andRespond(withSuccess("""
                        {"keys":[{"id":"rev","name":"매출(영업수익)","kind":"flow","quarterly":true,"separateFor":["SKT"],"aliases":["매출"]},
                                 {"id":"dps","name":"주당 배당금","kind":"none","quarterly":false}]}
                        """, MediaType.APPLICATION_JSON));

        assertThat(client.metricKeys()).containsExactly(
                new com.telescope.research.dashboard.dto.MetricKeyResponse("rev", "매출(영업수익)", "flow", true, List.of("SKT")),
                new com.telescope.research.dashboard.dto.MetricKeyResponse("dps", "주당 배당금", "none", false, List.of()));
    }

    @ParameterizedTest
    @ValueSource(strings = {"{\"keys\":[]}", "{\"keys\":[{\"id\":\"rev\",\"kind\":\"flow\"}]}", "{}",
            "{\"keys\":[{\"id\":\"rev\",\"name\":\"매출\",\"kind\":\"flow\",\"separateFor\":[\"SKT\",null]}]}"})
    void 계정_키_목록의_모양이_틀리면_F002(String body) {
        server.expect(requestTo("http://retrieval/internal/v1/financials/metrics/keys"))
                .andRespond(withSuccess(body, MediaType.APPLICATION_JSON));
        assertThatThrownBy(() -> client.metricKeys()).extracting("errorCode").isEqualTo(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }

    @Test
    void 계정_키_경로가_아직_없으면_F002() {
        server.expect(requestTo("http://retrieval/internal/v1/financials/metrics/keys"))
                .andRespond(withStatus(HttpStatusCode.valueOf(404)).contentType(MediaType.APPLICATION_JSON).body("{\"detail\":\"Not Found\"}"));
        assertThatThrownBy(() -> client.metricKeys()).extracting("errorCode").isEqualTo(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }

    @Test
    void 계정_키_목록도_내부_인증_실패는_다른_조회와_같이_C999() {
        server.expect(requestTo("http://retrieval/internal/v1/financials/metrics/keys"))
                .andRespond(withStatus(HttpStatusCode.valueOf(401)).contentType(MediaType.APPLICATION_JSON).body("{\"code\":\"BAD_KEY\"}"));
        assertThatThrownBy(() -> client.metricKeys()).extracting("errorCode").isEqualTo(ErrorCode.INTERNAL_SERVER_ERROR);
    }

    @Test
    void 문서_검색은_판_임베딩_기준_시점과_허용_문서를_보내고_조각을_받는다() {
        server.expect(requestTo("http://retrieval/internal/v1/documents/search"))
                .andExpect(method(HttpMethod.POST)).andExpect(header("X-Internal-Api-Key", "test-key"))
                .andExpect(content().json("""
                        {"dataVersion":{"id":3,"duckdbPath":"duckdb/finance-7.duckdb"},"asOfDate":"2026-12-07",
                         "embed":"model@rev","q":"해킹 비용","limit":8,
                         "documents":[{"documentVersionId":"88","docVersion":"ir:00159023:2025Q4@a1"}]}
                        """, JsonCompareMode.STRICT))
                .andRespond(withSuccess("""
                        {"asOfDate":"2026-12-07","hits":[{"documentVersionId":"88","docVersion":"ir:00159023:2025Q4@a1",
                          "documentKey":"ir:00159023:2025Q4","company":"SKT","docType":"IR","period":"2025Q4",
                          "publishedDate":"2026-02-05","unitId":"p3","page":3,"section":null,"tableIds":["t1"],
                          "text":"해킹 대응 비용","score":0.82,"cite":"[doc:88]"}],
                         "missingDocuments":[],"dataset":{"dataVersionId":3}}
                        """, MediaType.APPLICATION_JSON));

        var result = client.searchDocuments(VERSION, "model@rev", LocalDate.of(2026, 12, 7), "해킹 비용", 8, null,
                List.of(new RetrievalClient.SearchDocument("88", "ir:00159023:2025Q4@a1")));
        assertThat(result.hits()).singleElement().satisfies(h -> {
            assertThat(h.unitId()).isEqualTo("p3");
            assertThat(h.score()).isEqualTo(0.82);
        });
    }

    @ParameterizedTest
    @ValueSource(strings = {
            "{\"hits\":[],\"missingDocuments\":[],\"dataset\":{\"dataVersionId\":4}}",
            "{\"hits\":[{\"documentVersionId\":\"88\"}],\"missingDocuments\":[],\"dataset\":{\"dataVersionId\":3}}",
            "{\"missingDocuments\":[],\"dataset\":{\"dataVersionId\":3}}"})
    void 문서_검색_응답의_판이_다르거나_모양이_틀리면_F002(String body) {
        server.expect(requestTo("http://retrieval/internal/v1/documents/search"))
                .andRespond(withSuccess(body, MediaType.APPLICATION_JSON));
        assertThatThrownBy(() -> client.searchDocuments(VERSION, "m@r", LocalDate.of(2026, 12, 7), "q", 8, "SKT", List.of()))
                .extracting("errorCode").isEqualTo(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }

    @Test
    void 문서_검색_경로가_아직_없으면_F002() {
        server.expect(requestTo("http://retrieval/internal/v1/documents/search"))
                .andRespond(withStatus(HttpStatusCode.valueOf(404)).contentType(MediaType.APPLICATION_JSON).body("{\"detail\":\"Not Found\"}"));
        assertThatThrownBy(() -> client.searchDocuments(VERSION, "m@r", LocalDate.of(2026, 12, 7), "q", 8, null, List.of()))
                .extracting("errorCode").isEqualTo(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }
    static final String NEWS_DOC = """
            {"id":"news:1111111111111111","kind":"news","company":"KT","title":"통신 요금 인하","publisher":"방송사",
             "date":"2025-07-01","summary":"요금 경쟁","figures":[],"url":"https://news.example/1","tags":[],
             "uploaded":false,"img":null}""";

    @Test
    void 뉴스_검색은_판_검색어_회사_건수를_보내고_기사와_이유를_받는다() {
        server.expect(requestTo("http://retrieval/internal/v1/news/search"))
                .andExpect(method(HttpMethod.POST)).andExpect(header("X-Internal-Api-Key", "test-key"))
                .andExpect(content().json("""
                        {"dataVersion":{"id":3,"duckdbPath":"duckdb/finance-7.duckdb"},"q":"kt 요금","company":["KT"],"limit":50}
                        """, JsonCompareMode.STRICT))
                .andRespond(withSuccess("{\"data\":[{\"doc\":" + NEWS_DOC + ",\"why\":\"회사 KT\","
                        + "\"publishedAt\":\"2025-06-30T16:00:00Z\",\"hasBody\":true}],\"total\":7,"
                        + "\"dataset\":{\"dataVersionId\":3}}", MediaType.APPLICATION_JSON));

        var result = client.searchNews(VERSION, "kt 요금", List.of("KT"), 50);
        assertThat(result.total()).isEqualTo(7);
        assertThat(result.data()).singleElement().satisfies(h -> {
            assertThat(h.doc().id()).isEqualTo("news:1111111111111111");
            assertThat(h.doc().date()).isEqualTo(LocalDate.of(2025, 7, 1));
            assertThat(h.why()).isEqualTo("회사 KT");
        });
    }

    @Test
    void 뉴스_검색어와_회사가_없으면_본문에서_뺀다() {
        server.expect(requestTo("http://retrieval/internal/v1/news/search"))
                .andExpect(content().json("""
                        {"dataVersion":{"id":3,"duckdbPath":"duckdb/finance-7.duckdb"},"limit":50}
                        """, JsonCompareMode.STRICT))
                .andRespond(withSuccess("{\"data\":[],\"total\":0,\"dataset\":{\"dataVersionId\":3}}",
                        MediaType.APPLICATION_JSON));
        assertThat(client.searchNews(VERSION, null, List.of(), 50).data()).isEmpty();
    }

    @ParameterizedTest
    @ValueSource(strings = {
            "{\"data\":[],\"total\":0,\"dataset\":{\"dataVersionId\":4}}",
            "{\"data\":[],\"dataset\":{\"dataVersionId\":3}}",
            "{\"data\":[{\"doc\":{\"id\":\"1\",\"kind\":\"news\"},\"why\":\"\"}],\"total\":1,\"dataset\":{\"dataVersionId\":3}}",
            "{\"data\":[{\"why\":\"\"}],\"total\":1,\"dataset\":{\"dataVersionId\":3}}"})
    void 뉴스_검색_응답의_판이_다르거나_모양이_틀리면_F002(String body) {
        server.expect(requestTo("http://retrieval/internal/v1/news/search"))
                .andRespond(withSuccess(body, MediaType.APPLICATION_JSON));
        assertThatThrownBy(() -> client.searchNews(VERSION, null, List.of(), 50))
                .extracting("errorCode").isEqualTo(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }

    @Test
    void 판에_뉴스가_없으면_구분되는_예외이고_코드는_C002다() {
        server.expect(requestTo("http://retrieval/internal/v1/news/search"))
                .andRespond(withStatus(HttpStatusCode.valueOf(422)).contentType(MediaType.APPLICATION_JSON)
                        .body("{\"code\":\"NEWS_UNAVAILABLE\",\"message\":\"\"}"));
        assertThatThrownBy(() -> client.searchNews(VERSION, null, List.of(), 50))
                .isInstanceOf(NewsUnavailableException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
    }

    @Test
    void 기사_열기는_판만_보내고_doc만_돌려주며_없는_기사는_C002다() {
        server.expect(requestTo("http://retrieval/internal/v1/news/articles/2222222222222222"))
                .andExpect(content().json("{\"dataVersion\":{\"id\":3,\"duckdbPath\":\"duckdb/finance-7.duckdb\"}}",
                        JsonCompareMode.STRICT))
                .andRespond(withSuccess("{\"doc\":" + NEWS_DOC + ",\"bodyText\":\"본문\",\"corps\":[],\"sources\":[],"
                        + "\"dataset\":{\"dataVersionId\":3}}", MediaType.APPLICATION_JSON));
        server.expect(requestTo("http://retrieval/internal/v1/news/articles/ffffffffffffffff"))
                .andRespond(withStatus(HttpStatusCode.valueOf(404)).contentType(MediaType.APPLICATION_JSON)
                        .body("{\"code\":\"NEWS_NOT_FOUND\",\"message\":\"\"}"));

        NewsDocumentResponse opened = client.newsArticle(VERSION, "2222222222222222");
        assertThat(opened.id()).isEqualTo("news:1111111111111111");
        assertThat(opened.pending()).isFalse();  // 판 기사에는 pending 칸이 없다(#760)
        assertThatThrownBy(() -> client.newsArticle(VERSION, "ffffffffffffffff"))
                .extracting("errorCode").isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
    }
}
