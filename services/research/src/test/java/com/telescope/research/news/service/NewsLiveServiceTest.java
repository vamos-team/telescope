package com.telescope.research.news.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.company.TestCompanies;
import com.telescope.research.datasync.service.DataSyncProperties;
import com.telescope.research.infra.python.NewsLiveCard;
import com.telescope.research.infra.python.NewsPinned;
import com.telescope.research.infra.python.NewsLiveClient;
import com.telescope.research.infra.python.NewsLiveException;
import com.telescope.research.infra.python.NewsThumbnail;
import com.telescope.research.news.dto.NewsLiveSearchResponse;
import com.telescope.research.news.dto.NewsPinRequest;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Map;
import java.util.stream.IntStream;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/** 뉴스 실시간 검색·고르기(#686): 회사·검색어 확인, 같은 검색 캐시, 사용자별 빈도 제한, 내부 실패 → 화면 오류. */
class NewsLiveServiceTest {

    /** 회사 표 시드와 같은 고유번호 → 짧은 이름(순서 포함, 오류 문구의 회사 순서가 이 순서다). */
    static final Map<String, String> NAMES = TestCompanies.seedNames();
    static final NewsLiveCard CARD = new NewsLiveCard("news:0123456789abcdef", "news", "KT", "기사", "언론사", "2026-12-09",
            null, "요약", "https://n/1", Map.of("originallink", "https://n/1"));

    NewsLiveClient client;
    MutableClock clock;
    NewsLiveService service;

    @BeforeEach
    void setUp() {
        client = mock(NewsLiveClient.class);
        clock = new MutableClock(Instant.parse("2026-12-09T00:00:00Z"));
        service = new NewsLiveService(client, TestCompanies.of(NAMES), clock);
        when(client.search(anyString(), anyString(), anyInt(), anyString())).thenReturn(List.of(CARD));
    }

    @Test
    void 회사를_고유번호로_바꿔_찾고_같은_검색은_잠깐_캐시에서_돌려준다() {
        assertThat(service.search(7L, "KT", "  요금 인하 ", null).items()).containsExactly(CARD);
        assertThat(service.search(8L, "KT", "요금 인하", null).items()).containsExactly(CARD);  // 다른 사람이어도 캐시
        verify(client, times(1)).search("요금 인하", "00190321", NewsLiveService.DISPLAY, "date");

        clock.add(NewsLiveService.CACHE_TTL.plusSeconds(1));
        service.search(7L, "KT", "요금 인하", null);
        verify(client, times(2)).search("요금 인하", "00190321", NewsLiveService.DISPLAY, "date");
    }

    @Test
    void 정렬은_최신순이_기본이고_관련도순은_따로_캐시하며_목록_밖_정렬은_C001이다() {
        service.search(7L, "KT", "유심 해킹", null);
        service.search(7L, "KT", "유심 해킹", "sim");
        service.search(7L, "KT", "유심 해킹", " sim ");   // 같은 정렬은 캐시
        verify(client, times(1)).search("유심 해킹", "00190321", NewsLiveService.DISPLAY, "date");
        verify(client, times(1)).search("유심 해킹", "00190321", NewsLiveService.DISPLAY, "sim");

        assertThatThrownBy(() -> service.search(7L, "KT", "유심 해킹", "relevance"))
                .extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT);
    }

    @Test
    void 회사나_검색어가_틀리면_C001이다() {
        assertThatThrownBy(() -> service.search(7L, "SK텔레콤", "요금", null)).hasMessage("회사는 SKT, KT, LGU+, SKB 중 하나여야 합니다.");
        assertThatThrownBy(() -> service.search(7L, "KT", "  ", null)).extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT);
        assertThatThrownBy(() -> service.search(7L, "KT", "가".repeat(101), null)).extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT);
        verify(client, times(0)).search(anyString(), anyString(), anyInt(), anyString());
    }

    @Test
    void 사용자마다_1분에_10번까지_찾고_넘으면_D003이다() {
        for (int i = 0; i < NewsLiveService.SEARCH_PER_MINUTE; i++) {
            service.search(7L, "SKT", "검색 " + i, null);
        }
        assertThatThrownBy(() -> service.search(7L, "SKT", "검색 넘침", null)).extracting("errorCode").isEqualTo(ErrorCode.NEWS_LIVE_TOO_MANY);
        service.search(8L, "SKT", "다른 사람", null);                       // 다른 사람은 따로 센다
        service.search(7L, "SKT", "검색 0", null);                          // 캐시는 세지 않는다
        clock.add(Duration.ofMinutes(1));
        service.search(7L, "SKT", "1분 뒤", null);                          // 창이 지나면 다시 된다
    }

    @Test
    void 내부_실패는_입력_오류면_C001_나머지는_D002로_바꾼다() {
        when(client.search(anyString(), anyString(), anyInt(), anyString()))
                .thenThrow(new NewsLiveException(NewsLiveException.Kind.UNAVAILABLE, "뉴스 실시간 검색을 지금 쓸 수 없습니다.", null));
        assertThatThrownBy(() -> service.search(7L, "KT", "요금", null)).extracting("errorCode").isEqualTo(ErrorCode.NEWS_LIVE_UNAVAILABLE);

        when(client.pin(anyString(), anyString(), any()))
                .thenThrow(new NewsLiveException(NewsLiveException.Kind.INVALID, "목록 언론사 기사가 아닙니다", null));
        assertThatThrownBy(() -> service.pin(7L, new NewsPinRequest("KT", "요금", Map.of("originallink", "x"))))
                .isInstanceOf(BusinessException.class).hasMessage("목록 언론사 기사가 아닙니다")
                .extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT);
    }

    @Test
    void 고르기는_기사_문서_ID와_다음_적재_안내를_돌려준다() {
        when(client.pin("00243988", "망 투자", Map.of("originallink", "https://n/1"))).thenReturn(new NewsPinned("0123456789abcdef", null));

        var response = service.pin(7L, new NewsPinRequest("SKB", " 망 투자 ", Map.of("originallink", "https://n/1")));

        assertThat(response.articleId()).isEqualTo("news:0123456789abcdef");
        assertThat(response.note()).isEqualTo(NewsLiveService.PIN_NOTE);
        assertThatThrownBy(() -> service.pin(7L, new NewsPinRequest("삼성", "", Map.of("x", 1))))
                .extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT);
    }

    @Test
    void 고르기의_검색어는_검색과_같이_앞뒤_공백을_뺀_뒤_100자까지다() {
        String hundred = "가".repeat(100);
        when(client.pin("00190321", hundred, Map.of("originallink", "https://n/1"))).thenReturn(new NewsPinned("0123456789abcdef", null));

        assertThat(service.pin(7L, new NewsPinRequest("KT", " " + hundred + " ", Map.of("originallink", "https://n/1")))
                .articleId()).isEqualTo("news:0123456789abcdef");
        assertThatThrownBy(() -> service.pin(7L, new NewsPinRequest("KT", hundred + "가", Map.of("originallink", "https://n/1"))))
                .extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT);
    }

    @Test
    void 회사를_안_보내면_검색어에서_찾아_그_회사로_검색한다() {
        NewsLiveSearchResponse res = service.search(7L, null, "SKT 유심 해킹", null);

        assertThat(res.company()).isEqualTo("SKT");
        assertThat(res.items()).containsExactly(CARD);
        verify(client, times(1)).search("SKT 유심 해킹", "00159023", NewsLiveService.DISPLAY, "date");
    }

    @Test
    void 검색어에서_회사를_못_찾으면_네이버를_안_부르고_company_null로_비워_돌려준다() {
        NewsLiveSearchResponse res = service.search(7L, null, "요금 인하", null);

        assertThat(res.company()).isNull();
        assertThat(res.items()).isEmpty();
        verify(client, times(0)).search(anyString(), anyString(), anyInt(), anyString());
    }

    @Test
    void 회사를_보내면_검색어에_회사가_없어도_그_회사로_검색한다() {
        NewsLiveSearchResponse res = service.search(7L, "KT", "요금 인하", null);

        assertThat(res.company()).isEqualTo("KT");
        verify(client, times(1)).search("요금 인하", "00190321", NewsLiveService.DISPLAY, "date");
    }

    @Test
    void 검색어의_별칭도_설정으로_회사를_찾는다() {
        NewsLiveService withAlias = new NewsLiveService(client,
                TestCompanies.of(NAMES, Map.of("SKT", List.of("sk텔레콤"))), clock);

        assertThat(withAlias.search(7L, null, "sk텔레콤 실적", null).company()).isEqualTo("SKT");
        verify(client, times(1)).search("sk텔레콤 실적", "00159023", NewsLiveService.DISPLAY, "date");
    }

    @Test
    void 썸네일은_안전한_주소만_수집기에_넘기고_주소마다_imageUrl을_순서대로_돌려준다() {
        when(client.thumbnails(List.of("https://news.example/1", "https://news.example/2")))
                .thenReturn(List.of(new NewsThumbnail("https://news.example/1", "https://img/1.jpg"),
                        new NewsThumbnail("https://news.example/2", null)));

        var res = service.thumbnails(7L,
                List.of("https://news.example/1", " https://news.example/2 ", "https://news.example/1"));

        // 중복·앞뒤 공백을 뺀 뒤 순서를 지켜 돌려준다. 못 받은 주소는 null
        assertThat(res.items()).containsExactly(new NewsThumbnail("https://news.example/1", "https://img/1.jpg"),
                new NewsThumbnail("https://news.example/2", null));
        verify(client, times(1)).thumbnails(List.of("https://news.example/1", "https://news.example/2"));
    }

    @Test
    void 안전하지_않은_주소는_수집기에_넘기지_않고_null로_돌려준다() {
        // IP·localhost·내부망 이름·다른 스킴·사용자정보·틀린 주소 모두 서버가 대신 받아 오지 않는다(SSRF)
        var unsafe = List.of("http://127.0.0.1/a", "https://localhost/b", "ftp://news.example/c",
                "https://169.254.169.254/latest", "https://internal/d", "https://[::1]/e",
                "https://user@news.example/f", "틀린 주소",
                // 끝의 점(FQDN 표기)으로 내부 이름 검사를 피하지 못한다
                "https://localhost./g", "https://service.internal./h", "https://news.local../i", "https://./j");

        var res = service.thumbnails(7L, unsafe);

        assertThat(res.items()).hasSize(unsafe.size()).allMatch(t -> t.imageUrl() == null);
        verify(client, times(0)).thumbnails(anyList());
    }

    @Test
    void 수집기_호출이_실패하거나_시간을_넘기면_오류_대신_모두_null로_돌려준다() {
        when(client.thumbnails(anyList()))
                .thenThrow(new NewsLiveException(NewsLiveException.Kind.FAILED, "썸네일을 불러오지 못했습니다.", null));

        var res = service.thumbnails(7L, List.of("https://news.example/1"));

        assertThat(res.items()).containsExactly(new NewsThumbnail("https://news.example/1", null));
    }

    @Test
    void 썸네일_주소가_비었거나_상한을_넘으면_C001이다() {
        assertThatThrownBy(() -> service.thumbnails(7L, List.of()))
                .extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT);
        var many = IntStream.rangeClosed(0, NewsLiveService.THUMBNAILS_MAX)
                .mapToObj(i -> "https://news.example/" + i).toList();
        assertThatThrownBy(() -> service.thumbnails(7L, many))
                .extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT);
        verify(client, times(0)).thumbnails(anyList());
    }

    @Test
    void 썸네일도_사용자마다_1분_빈도_제한이_있다() {
        when(client.thumbnails(anyList())).thenReturn(List.of());
        for (int i = 0; i < NewsLiveService.THUMBNAILS_PER_MINUTE; i++) {
            service.thumbnails(7L, List.of("https://news.example/" + i));
        }
        assertThatThrownBy(() -> service.thumbnails(7L, List.of("https://news.example/x")))
                .extracting("errorCode").isEqualTo(ErrorCode.NEWS_LIVE_TOO_MANY);
    }

    @Test
    void 거부된_주소만_보낸_요청도_빈도_제한에_센다() {
        for (int i = 0; i < NewsLiveService.THUMBNAILS_PER_MINUTE; i++) {
            service.thumbnails(7L, List.of("http://localhost/" + i));
        }
        assertThatThrownBy(() -> service.thumbnails(7L, List.of("http://localhost/x")))
                .extracting("errorCode").isEqualTo(ErrorCode.NEWS_LIVE_TOO_MANY);
        verify(client, times(0)).thumbnails(anyList());
    }

    @Test
    void 끝에_점이_붙은_공개_도메인은_점을_떼고_그대로_받는다() {
        assertThat(NewsLiveService.isSafeArticleUrl("https://news.example./1")).isTrue();
    }

    /** 시각을 앞으로 돌릴 수 있는 시계. */
    static final class MutableClock extends Clock {
        private Instant now;

        MutableClock(Instant now) {
            this.now = now;
        }

        void add(Duration d) {
            now = now.plus(d);
        }

        @Override
        public ZoneId getZone() {
            return ZoneOffset.UTC;
        }

        @Override
        public Clock withZone(ZoneId zone) {
            return this;
        }

        @Override
        public Instant instant() {
            return now;
        }
    }
}
