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
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.content;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.header;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withStatus;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

/** 뉴스 실시간 검색·고르기 내부 호출(#686, ai-contract 2.21): 경로·헤더·본문과 내부 응답 → 실패 종류 매핑. */
class NewsLiveClientHttpTest {

    private static final String BASE = "http://ingestion-worker:8000";
    private static final String KEY = "test-key";

    MockRestServiceServer server;
    NewsLiveClientHttp client;

    @BeforeEach
    void setUp() {
        PythonAiClientProperties props = new PythonAiClientProperties(
                "http", BASE, BASE, KEY, Duration.ofSeconds(2), Duration.ofSeconds(5), Duration.ofSeconds(3));
        RestClient.Builder builder = PythonAiClientConfig.builder(BASE, props, Duration.ofSeconds(30));
        server = MockRestServiceServer.bindTo(builder).build();
        client = new NewsLiveClientHttp(builder.build());
    }

    @Test
    void 검색은_규약대로_보내고_카드와_네이버_원본을_받는다() {
        server.expect(requestTo(BASE + "/internal/v1/news/live-search"))
                .andExpect(method(HttpMethod.POST))
                .andExpect(header("X-Internal-Api-Key", KEY))
                .andExpect(content().json("{\"query\":\"요금\",\"corpCode\":\"00159023\",\"display\":30,\"sort\":\"sim\"}", JsonCompareMode.STRICT))
                .andRespond(withSuccess("""
                        {"items":[{"id":"news:0123456789abcdef","kind":"news","company":"SKT","title":"기사","publisher":"언론사",
                          "date":"2026-12-09","publishedAt":null,"summary":"요약","figures":[],"url":"https://n/1","tags":[],
                          "item":{"originallink":"https://n/1"}}]}""", MediaType.APPLICATION_JSON));

        List<NewsLiveCard> items = client.search("요금", "00159023", 30, "sim");

        assertThat(items).singleElement().satisfies(c -> {
            assertThat(c.id()).isEqualTo("news:0123456789abcdef");
            assertThat(c.item()).containsEntry("originallink", "https://n/1");
        });
        server.verify();
    }

    @Test
    void 고르기는_규약대로_보내고_기사_키를_받는다() {
        server.expect(requestTo(BASE + "/internal/v1/news/pins"))
                .andExpect(content().json("{\"corpCode\":\"00159023\",\"query\":\"요금\",\"item\":{\"originallink\":\"https://n/1\"}}",
                        JsonCompareMode.STRICT))
                .andRespond(withSuccess("{\"articleId\":\"0123456789abcdef\",\"selectedFile\":\"news_selected/x.json\",\"page\":\"saved\","
                        + "\"publishedDate\":\"2025-04-22\"}", MediaType.APPLICATION_JSON));

        // 서버가 계산한 발행일을 함께 받는다(#758)
        assertThat(client.pin("00159023", "요금", Map.of("originallink", "https://n/1")))
                .isEqualTo(new NewsPinned("0123456789abcdef", java.time.LocalDate.of(2025, 4, 22)));
    }

    @Test
    void 회사_표에_있는_회사면_검색과_고르기에_회사_정보를_싣는다() {
        PythonAiClientProperties props = new PythonAiClientProperties(
                "http", BASE, BASE, KEY, Duration.ofSeconds(2), Duration.ofSeconds(5), Duration.ofSeconds(3));
        RestClient.Builder builder = PythonAiClientConfig.builder(BASE, props, Duration.ofSeconds(30));
        MockRestServiceServer withCompanies = MockRestServiceServer.bindTo(builder).build();
        var catalog = com.telescope.research.company.TestCompanies.seed();
        NewsLiveClientHttp companyClient = new NewsLiveClientHttp(builder.build(),
                code -> catalog.all().stream().filter(c -> c.corpCode().equals(code)).findFirst());
        withCompanies.expect(requestTo(BASE + "/internal/v1/news/live-search"))
                .andExpect(content().json("{\"query\":\"요금\",\"corpCode\":\"00231363\",\"display\":30,\"sort\":\"date\","
                        + "\"company\":{\"shortName\":\"LGU+\",\"name\":\"LG유플러스\"}}", JsonCompareMode.STRICT))
                .andRespond(withSuccess("{\"items\":[]}", MediaType.APPLICATION_JSON));
        withCompanies.expect(requestTo(BASE + "/internal/v1/news/pins"))
                .andExpect(content().json("{\"corpCode\":\"99999999\",\"query\":\"\",\"item\":{}}", JsonCompareMode.STRICT))
                .andRespond(withSuccess("{\"articleId\":\"0123456789abcdef\"}", MediaType.APPLICATION_JSON));

        assertThat(companyClient.search("요금", "00231363", 30, "date")).isEmpty();
        companyClient.pin("99999999", "", Map.of());     // 회사 표에 없으면 싣지 않는다(지금과 같은 본문)
        withCompanies.verify();
    }

    @Test
    void 고른_기사_읽기는_기사_ID와_기준_시점을_보내고_snake_case_기사를_받는다() {
        server.expect(requestTo(BASE + "/internal/v1/news/pins/lookup"))
                .andExpect(content().json("{\"articleIds\":[\"0123456789abcdef\",\"ffffffffffffffff\"],\"asOfDate\":\"2025-06-30\"}",
                        JsonCompareMode.STRICT))
                .andRespond(withSuccess("""
                        {"articles":[{"article_id":"0123456789abcdef","title":"기사","publisher":"전자신문","published_date":"2025-04-22",
                          "url":"https://n/1","description":"요약","body_text":null,"corp_codes":["00159023"],
                          "cite":"[news:0123456789abcdef]","requested_ids":["0123456789abcdef"]}],
                         "missing":["ffffffffffffffff"]}""", MediaType.APPLICATION_JSON));

        NewsPinnedLookup got = client.lookup(List.of("0123456789abcdef", "ffffffffffffffff"), java.time.LocalDate.of(2025, 6, 30));

        assertThat(got.missing()).containsExactly("ffffffffffffffff");
        assertThat(got.articles()).singleElement().satisfies(a -> {
            assertThat(a.articleId()).isEqualTo("0123456789abcdef");
            assertThat(a.publishedDate()).isEqualTo(java.time.LocalDate.of(2025, 4, 22));
            assertThat(a.bodyText()).isNull();
            assertThat(a.imageUrl()).isNull();  // image_url 칸이 없는 예전 수집 서버(#778 전)도 읽는다
            assertThat(a.corpCodes()).containsExactly("00159023");
        });
        server.verify();
        server.reset();

        server.expect(requestTo(BASE + "/internal/v1/news/pins/lookup")).andRespond(withStatus(HttpStatus.NOT_IMPLEMENTED));
        assertThatThrownBy(() -> client.lookup(List.of("0123456789abcdef"), null))
                .extracting("kind").isEqualTo(NewsLiveException.Kind.UNAVAILABLE);
    }

    @Test
    void 썸네일_조회는_규약대로_보내고_주소마다_imageUrl을_받는다() {
        server.expect(requestTo(BASE + "/internal/v1/news/live-thumbnails"))
                .andExpect(method(HttpMethod.POST))
                .andExpect(header("X-Internal-Api-Key", KEY))
                .andExpect(content().json("{\"urls\":[\"https://n/1\",\"https://n/2\"]}", JsonCompareMode.STRICT))
                .andRespond(withSuccess("{\"items\":[{\"url\":\"https://n/1\",\"imageUrl\":\"https://img/1.jpg\"},"
                        + "{\"url\":\"https://n/2\",\"imageUrl\":null}]}", MediaType.APPLICATION_JSON));

        List<NewsThumbnail> items = client.thumbnails(List.of("https://n/1", "https://n/2"));

        assertThat(items).containsExactly(new NewsThumbnail("https://n/1", "https://img/1.jpg"),
                new NewsThumbnail("https://n/2", null));
        server.verify();
    }

    @Test
    void 썸네일_조회_실패는_FAILED다() {
        server.expect(requestTo(BASE + "/internal/v1/news/live-thumbnails"))
                .andRespond(withStatus(HttpStatus.BAD_GATEWAY));
        assertThatThrownBy(() -> client.thumbnails(List.of("https://n/1")))
                .hasMessage(NewsLiveClientHttp.THUMBNAILS_FAILED).extracting("kind").isEqualTo(NewsLiveException.Kind.FAILED);
    }

    @Test
    void 내부_응답에_따라_실패_종류를_가른다() {
        server.expect(requestTo(BASE + "/internal/v1/news/pins")).andRespond(withStatus(HttpStatus.UNPROCESSABLE_ENTITY)
                .contentType(MediaType.APPLICATION_JSON).body("{\"detail\":\"목록 언론사 기사가 아닙니다\"}"));
        assertThatThrownBy(() -> client.pin("00159023", "", Map.of("x", 1)))
                .isInstanceOf(NewsLiveException.class).hasMessage("목록 언론사 기사가 아닙니다")
                .extracting("kind").isEqualTo(NewsLiveException.Kind.INVALID);
        server.reset();

        server.expect(requestTo(BASE + "/internal/v1/news/live-search")).andRespond(withStatus(HttpStatus.SERVICE_UNAVAILABLE)
                .contentType(MediaType.APPLICATION_JSON).body("{\"detail\":\"네이버 뉴스 키가 없어 실시간 검색을 할 수 없습니다.\"}"));
        assertThatThrownBy(() -> client.search("요금", "00159023", 30, "date"))
                .extracting("kind").isEqualTo(NewsLiveException.Kind.UNAVAILABLE);
        server.reset();

        server.expect(requestTo(BASE + "/internal/v1/news/live-search")).andRespond(withStatus(HttpStatus.NOT_IMPLEMENTED));
        assertThatThrownBy(() -> client.search("요금", "00159023", 30, "date"))
                .extracting("kind").isEqualTo(NewsLiveException.Kind.UNAVAILABLE);
        server.reset();

        server.expect(requestTo(BASE + "/internal/v1/news/live-search")).andRespond(withStatus(HttpStatus.BAD_GATEWAY));
        assertThatThrownBy(() -> client.search("요금", "00159023", 30, "date"))
                .hasMessage(NewsLiveClientHttp.SEARCH_FAILED).extracting("kind").isEqualTo(NewsLiveException.Kind.FAILED);
    }

    /** 고른 기사 읽기 응답의 썸네일 칸(image_url)을 받는다(#778). */
    @Test
    void 고른_기사_읽기는_썸네일을_받는다() {
        server.expect(requestTo(BASE + "/internal/v1/news/pins/lookup"))
                .andRespond(withSuccess("""
                        {"articles":[{"article_id":"0123456789abcdef","title":"기사","publisher":"전자신문","published_date":"2025-04-22",
                          "url":"https://n/1","description":"요약","body_text":"본문","image_url":"https://img/1.jpg",
                          "corp_codes":["00159023"],"cite":"[news:0123456789abcdef]","requested_ids":["0123456789abcdef"]}],
                         "missing":[]}""", MediaType.APPLICATION_JSON));

        NewsPinnedLookup got = client.lookup(List.of("0123456789abcdef"), null);

        assertThat(got.articles()).singleElement().satisfies(a -> assertThat(a.imageUrl()).isEqualTo("https://img/1.jpg"));
        server.verify();
    }
}
