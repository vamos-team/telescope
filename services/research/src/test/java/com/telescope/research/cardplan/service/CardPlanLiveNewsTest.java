package com.telescope.research.cardplan.service;

import com.telescope.research.company.TestCompanies;
import com.telescope.research.datasync.service.DataSyncProperties;
import com.telescope.research.infra.python.NewsLiveClient;
import com.telescope.research.infra.python.NewsPinned;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/** 카드 구성 결과의 네이버 뉴스 카드 고르기(#759): 상한, 같은 원본 한 번, 회사·item 없음, 판 카드는 그대로. */
class CardPlanLiveNewsTest {

    final NewsLiveClient newsLive = mock(NewsLiveClient.class);
    final CardPlanLiveNews liveNews = new CardPlanLiveNews(newsLive,
            TestCompanies.of(Map.of("00159023", "SKT", "00190321", "KT")));

    static Map<String, Object> live(String key, String company, Map<String, Object> item) {
        return Map.of("key", key, "kind", "news", "articleId", "news:aaaaaaaaaaaaaaaa", "publishedDate", "2026-03-01",
                "source", "live", "company", company, "item", item);
    }

    static Map<String, Object> item(int n) {
        return Map.of("title", "기사 " + n, "originallink", "https://www.etnews.com/" + n);
    }

    JsonNode run(List<Map<String, Object>> cards) {
        return liveNews.pinLiveNews(CardPlanJson.tree(Map.of("cards", cards, "links", List.of())), 1L, 7L);
    }

    @Test
    void 네_번째_네이버_카드부터는_고르지_않고_뺀다() {
        when(newsLive.pin(anyString(), anyString(), any())).thenAnswer(inv ->
                new NewsPinned(String.valueOf(((Map<?, ?>) inv.getArgument(2)).get("title")).replace("기사 ", "f").repeat(16)
                        .substring(0, 16), LocalDate.of(2026, 3, 1)));
        List<Map<String, Object>> cards = new ArrayList<>();
        for (int i = 1; i <= 4; i++) {
            cards.add(live("n" + i, "SKT", item(i)));
        }

        JsonNode out = run(cards);

        verify(newsLive, times(3)).pin(eq("00159023"), eq(""), any());
        assertThat(out.path("cards").get(3).path("articleId").isNull()).isTrue();  // CardPlanCheck가 뺀다
        assertThat(out.path("meta").isMissingNode()).isTrue();                     // 상한 초과는 저장 실패 경고가 아니다
    }

    @Test
    void 같은_원본은_한_번만_고르고_회사나_item이_없으면_고르지_않는다() {
        when(newsLive.pin("00159023", "", item(1))).thenReturn(new NewsPinned("bbbbbbbbbbbbbbbb", LocalDate.of(2026, 3, 1)));

        // 네이버 카드는 세 장까지 본다: n1·n2(같은 원본), n3(모르는 회사). item이 없는 카드는 따로 본다
        JsonNode out = run(List.of(live("n1", "SKT", item(1)), live("n2", "SKT", item(1)), live("n3", "삼성", item(2)),
                Map.of("key", "b1", "kind", "news", "articleId", "1111111111111111", "publishedDate", "2026-02-01")));
        JsonNode noItem = run(List.of(
                Map.of("key", "n4", "kind", "news", "articleId", "news:aaaaaaaaaaaaaaaa", "source", "live", "company", "SKT")));

        verify(newsLive, times(1)).pin("00159023", "", item(1));
        verify(newsLive, never()).pin(eq("00190321"), anyString(), any());
        assertThat(out.path("cards").get(0).path("articleId").asString()).isEqualTo("bbbbbbbbbbbbbbbb");
        assertThat(out.path("cards").get(1).path("articleId").asString()).isEqualTo("bbbbbbbbbbbbbbbb");
        assertThat(out.path("cards").get(2).path("articleId").isNull()).isTrue();   // 모르는 회사
        assertThat(out.path("cards").get(3).path("articleId").asString()).isEqualTo("1111111111111111");  // 판 기사는 그대로
        assertThat(out.path("meta").path("warnings").get(0).asString()).isEqualTo(CardPlanLiveNews.SAVE_FAILED_WARNING.formatted(1));
        assertThat(noItem.path("cards").get(0).path("articleId").isNull()).isTrue();  // item 없음
        assertThat(noItem.path("meta").path("warnings").get(0).asString()).isEqualTo(CardPlanLiveNews.SAVE_FAILED_WARNING.formatted(1));
    }
}
