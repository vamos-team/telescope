package com.telescope.research.document.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.company.service.CompanyCatalog;
import com.telescope.research.company.TestCompanies;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.service.DataSyncProperties;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.DocumentListItem;
import com.telescope.research.document.dto.NewsDocumentResponse;
import com.telescope.research.infra.python.NewsLiveClient;
import com.telescope.research.infra.python.NewsLiveException;
import com.telescope.research.infra.python.NewsPinnedArticle;
import com.telescope.research.infra.python.NewsPinnedLookup;
import com.telescope.research.infra.retrieval.NewsUnavailableException;
import com.telescope.research.infra.retrieval.RetrievalClient;
import com.telescope.research.infra.retrieval.RetrievalVersion;
import com.telescope.research.infra.retrieval.dto.NewsSearchResult;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

/** 뉴스 목록·기사 열기(#611). retrieval은 목으로 둔다. 실제 호출 모양은 {@code HttpRetrievalClientTest}가 본다. */
class NewsDocumentServiceTest {

    static final RetrievalVersion VERSION = new RetrievalVersion(3L, "duckdb/finance-3.duckdb");
    static final NewsDocumentResponse DOC = new NewsDocumentResponse("news:1111111111111111", "news", "KT",
            "통신 요금 인하", "방송사", LocalDate.of(2025, 7, 1), "요금 경쟁", List.of(), List.of(),
            "https://news.example/1", false, "https://img.example/1.jpg", false);

    final DataSyncService dataSync = mock(DataSyncService.class);
    final RetrievalClient retrieval = mock(RetrievalClient.class);
    final NewsLiveClient newsLive = mock(NewsLiveClient.class);
    final CompanyCatalog props = TestCompanies.of(Map.of("00159023", "SKT", "00190321", "KT", "00231363", "LGU+"));
    final NewsDocumentService service = new NewsDocumentService(dataSync, retrieval, newsLive, props);
    static final NewsPinnedArticle PINNED = new NewsPinnedArticle("2222222222222222", "SKT 유심 정보 유출", "전자신문",
            LocalDate.of(2025, 6, 30), "https://www.etnews.com/2025063001", "SKT 해킹", null, "https://img.etnews.com/1.jpg",
            List.of("00159023"),
            "[news:2222222222222222]");

    @BeforeEach
    void setUp() {
        DataVersion version = mock(DataVersion.class);
        when(version.getId()).thenReturn(3L);
        when(version.getFilePath()).thenReturn("duckdb/finance-3.duckdb");
        when(dataSync.activeVersion()).thenReturn(Optional.of(version));
    }

    @Test
    void 활성_판에서_회사와_검색어로_찾아_목록_줄로_바꾼다() {
        when(retrieval.searchNews(VERSION, "kt 요금", List.of("KT"), NewsDocumentService.LIST_LIMIT))
                .thenReturn(new NewsSearchResult(List.of(new NewsSearchResult.Hit(DOC, "회사 KT · 제목: 요금")), 1, null));

        assertThat(service.list(" kt ", "  kt 요금 ")).containsExactly(new DocumentListItem(DOC, "회사 KT · 제목: 요금"));
    }

    @Test
    void 회사와_검색어가_없으면_전체를_찾는다() {
        when(retrieval.searchNews(VERSION, null, List.of(), NewsDocumentService.LIST_LIMIT))
                .thenReturn(new NewsSearchResult(List.of(), 0, null));

        assertThat(service.list(null, " ")).isEmpty();
        verify(retrieval).searchNews(VERSION, null, List.of(), NewsDocumentService.LIST_LIMIT);
    }

    @Test
    void 모르는_회사는_찾지_않고_빈_목록이다() {
        assertThat(service.list("SK브로드밴드", null)).isEmpty();
        verifyNoInteractions(retrieval);
    }

    @Test
    void 판이_없거나_판에_뉴스가_없으면_빈_목록이다() {
        when(retrieval.searchNews(any(), any(), any(), anyInt())).thenThrow(new NewsUnavailableException());
        assertThat(service.list(null, null)).isEmpty();

        when(dataSync.activeVersion()).thenReturn(Optional.empty());
        assertThat(service.list(null, null)).isEmpty();
    }

    @Test
    void 검색어가_200자를_넘으면_C001() {
        assertThatThrownBy(() -> service.list(null, "가".repeat(201)))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_INPUT));
        verifyNoInteractions(retrieval);
    }

    @Test
    void retrieval_장애는_그대로_알린다() {
        when(retrieval.searchNews(any(), any(), any(), anyInt()))
                .thenThrow(new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE));

        assertThatThrownBy(() -> service.list(null, null)).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.FINANCIAL_DATA_UNAVAILABLE));
    }

    @Test
    void 기사를_활성_판에서_연다() {
        when(retrieval.newsArticle(VERSION, "1111111111111111")).thenReturn(DOC);

        assertThat(service.get("1111111111111111")).isEqualTo(DOC);
    }

    @ParameterizedTest
    @ValueSource(strings = {"", "a1", "1111111111111111x", "ABCDEF0123456789", "../1111111111111"})
    void 기사_ID_모양이_틀리면_부르지_않고_C002(String id) {
        assertThatThrownBy(() -> service.get(id)).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.RESOURCE_NOT_FOUND));
        verifyNoInteractions(retrieval);
    }

    @Test
    void 판이_없고_고른_기사에도_없으면_C002() {
        when(dataSync.activeVersion()).thenReturn(Optional.empty());
        when(newsLive.lookup(List.of("1111111111111111"), null))
                .thenReturn(new NewsPinnedLookup(List.of(), List.of("1111111111111111")));

        assertThatThrownBy(() -> service.get("1111111111111111")).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.RESOURCE_NOT_FOUND));
    }

    @Test
    void 판에_있으면_판의_기사이고_고른_기사는_찾지_않는다() {
        when(retrieval.newsArticle(VERSION, "1111111111111111")).thenReturn(DOC);

        assertThat(service.get("1111111111111111").pending()).isFalse();
        verifyNoInteractions(newsLive);
    }

    @Test
    void 판에_없으면_고른_기사로_열고_적재_전으로_표시한다() {
        when(retrieval.newsArticle(VERSION, "2222222222222222")).thenThrow(new BusinessException(ErrorCode.RESOURCE_NOT_FOUND));
        when(newsLive.lookup(List.of("2222222222222222"), null)).thenReturn(new NewsPinnedLookup(List.of(PINNED), List.of()));

        NewsDocumentResponse doc = service.get("2222222222222222");

        assertThat(doc.pending()).isTrue();
        assertThat(doc.id()).isEqualTo("news:2222222222222222");
        assertThat(doc.company()).isEqualTo("SKT");
        assertThat(doc.date()).isEqualTo(LocalDate.of(2025, 6, 30));
        assertThat(doc.summary()).isEqualTo("SKT 해킹");
        assertThat(doc.figures()).isEmpty();
        assertThat(doc.uploaded()).isFalse();
        assertThat(doc.img()).isEqualTo("https://img.etnews.com/1.jpg");  // 고를 때 받은 원문 페이지 썸네일(#778)
    }

    @Test
    void 고를_때_원문_페이지를_못_받은_기사는_썸네일이_없다() {
        NewsPinnedArticle noPage = new NewsPinnedArticle(PINNED.articleId(), PINNED.title(), PINNED.publisher(),
                PINNED.publishedDate(), PINNED.url(), PINNED.description(), null, "", PINNED.corpCodes(), PINNED.cite());
        when(retrieval.newsArticle(VERSION, "2222222222222222")).thenThrow(new BusinessException(ErrorCode.RESOURCE_NOT_FOUND));
        when(newsLive.lookup(List.of("2222222222222222"), null)).thenReturn(new NewsPinnedLookup(List.of(noPage), List.of()));

        NewsDocumentResponse doc = service.get("2222222222222222");

        assertThat(doc.pending()).isTrue();
        assertThat(doc.img()).isNull();  // 빈 글자도 없음으로 본다
    }

    @Test
    void 판에_뉴스가_없거나_활성_판이_없어도_고른_기사로_연다() {
        when(retrieval.newsArticle(VERSION, "2222222222222222")).thenThrow(new NewsUnavailableException());
        when(newsLive.lookup(List.of("2222222222222222"), null)).thenReturn(new NewsPinnedLookup(List.of(PINNED), List.of()));
        assertThat(service.get("2222222222222222").pending()).isTrue();

        when(dataSync.activeVersion()).thenReturn(Optional.empty());
        assertThat(service.get("2222222222222222").pending()).isTrue();
    }

    @Test
    void 판에도_고른_기사에도_없거나_수집_서버를_쓸_수_없으면_C002() {
        when(retrieval.newsArticle(VERSION, "2222222222222222")).thenThrow(new BusinessException(ErrorCode.RESOURCE_NOT_FOUND));
        when(newsLive.lookup(List.of("2222222222222222"), null))
                .thenReturn(new NewsPinnedLookup(List.of(), List.of("2222222222222222")))
                .thenThrow(new NewsLiveException(NewsLiveException.Kind.UNAVAILABLE, "쓸 수 없음", null));

        for (int i = 0; i < 2; i++) {
            assertThatThrownBy(() -> service.get("2222222222222222")).isInstanceOfSatisfying(BusinessException.class,
                    e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.RESOURCE_NOT_FOUND));
        }
    }

    @Test
    void retrieval_장애는_고른_기사로_덮지_않고_그대로_알린다() {
        when(retrieval.newsArticle(VERSION, "2222222222222222"))
                .thenThrow(new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE));

        assertThatThrownBy(() -> service.get("2222222222222222")).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.FINANCIAL_DATA_UNAVAILABLE));
        verifyNoInteractions(newsLive);
    }
}
