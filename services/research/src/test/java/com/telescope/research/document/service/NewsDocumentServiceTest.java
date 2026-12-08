package com.telescope.research.document.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.DocumentListItem;
import com.telescope.research.document.dto.NewsDocumentResponse;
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
            "https://news.example/1", false, "https://img.example/1.jpg");

    final DataSyncService dataSync = mock(DataSyncService.class);
    final RetrievalClient retrieval = mock(RetrievalClient.class);
    final NewsDocumentService service = new NewsDocumentService(dataSync, retrieval);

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
    void 판이_없으면_기사도_C002() {
        when(dataSync.activeVersion()).thenReturn(Optional.empty());

        assertThatThrownBy(() -> service.get("1111111111111111")).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.RESOURCE_NOT_FOUND));
    }
}
