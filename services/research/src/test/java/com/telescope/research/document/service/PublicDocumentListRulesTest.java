package com.telescope.research.document.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.DocumentListItem;
import com.telescope.research.document.dto.DocumentResponse;
import com.telescope.research.document.dto.NewsDocumentResponse;
import com.telescope.research.document.entity.Document;
import com.telescope.research.document.entity.DocumentVersion;
import com.telescope.research.document.repository.DocumentSummaryRepository;
import com.telescope.research.document.repository.DocumentVersionRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.test.util.ReflectionTestUtils;

import java.time.Clock;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import com.telescope.research.datasync.service.DataSyncProperties;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

/** 공용 문서 목록의 거르기·순서·응답 규칙. DB 없이 확인한다. 실제 조회는 {@link PublicDocumentListServiceTest}가 본다. */
class PublicDocumentListRulesTest {

    static final LocalDate TODAY = LocalDate.of(2026, 12, 4);

    final DataSyncService dataSync = mock(DataSyncService.class);
    final DocumentVersionRepository versions = mock(DocumentVersionRepository.class);
    final NewsDocumentService news = mock(NewsDocumentService.class);
    final DocumentSummaryRepository summaries = mock(DocumentSummaryRepository.class);
    final DataSyncProperties props = new DataSyncProperties(List.of(), 5, Map.of("00159023", "SKT", "00243988", "SKB", "00190321", "KT", "00231363", "LGU+"), Map.of("SKT", List.of("sk텔레콤"), "KT", List.of("케이티"), "LGU+", List.of("lgu", "lg유플러스", "유플러스"), "SKB", List.of("sk브로드밴드")));
    final PublicDocumentListService service = new PublicDocumentListService(dataSync, props, versions, summaries, news,
            Clock.fixed(Instant.parse("2026-12-04T03:00:00Z"), ZoneId.of("Asia/Seoul")));

    @BeforeEach
    void setUp() {
        DataVersion version = mock(DataVersion.class);
        when(version.getId()).thenReturn(3L);
        when(dataSync.activeVersion()).thenReturn(Optional.of(version));
        when(versions.findPublicForAnalysis(3L, TODAY)).thenReturn(List.of(
                document(1L, "IR", "SKT", "SK텔레콤 2026년 1분기 실적발표", "ir:00126380:2026Q1", "2026-05-08"),
                document(2L, "DART", "SKT", "분기보고서 (2026.09)", "dart:20261116002081", "2026-11-16"),
                document(3L, "PRELIM", "KT", "영업(잠정)실적", "prelim:20261107000123", "2026-11-07")));
    }

    @Test
    void 최신순으로_돌려주고_종류와_회사로_거른다() {
        assertThat(ids(null, null, null)).containsExactly(2L, 3L, 1L);
        assertThat(ids(List.of("dart", "ir"), "skt", null)).containsExactly(2L, 1L);
        assertThat(ids(null, "KT", null)).containsExactly(3L);
    }

    @Test
    void 제목에_맞은_낱말이_많은_문서가_먼저다() {
        assertThat(ids(null, null, "실적 1분기")).containsExactly(1L, 3L);
        assertThat(ids(null, null, "LG U+")).isEmpty();
    }

    @Test
    void 모르는_종류는_조회하지_않고_거절한다() {
        assertThatThrownBy(() -> service.list(List.of("internal"), null, null)).isInstanceOf(BusinessException.class);
        verifyNoInteractions(dataSync, versions);
    }

    @ParameterizedTest
    @CsvSource(nullValues = "없음", value = {
            "DART,   dart:20261116002081,   https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20261116002081",
            "PRELIM, prelim:20261107000123, https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20261107000123",
            "IR,     ir:00126380:2026Q1,    ''",
            "DART,   dart:123,              ''",
            "DART,   없음,                  ''"})
    void 문서_키를_싣고_DART_공시만_원문_주소를_채운다(String type, String key, String url) {
        DocumentResponse response = DocumentResponse.publicOf(document(1L, type, "SKT", "제목", key, "2026-11-16"), null);

        assertThat(response.documentKey()).isEqualTo(key);
        assertThat(response.url()).isEqualTo(url);
    }

    @Test
    void 뉴스만_요청하면_공용_문서를_읽지_않고_뉴스_서비스에_회사와_검색어를_넘긴다() {
        DocumentListItem item = new DocumentListItem(NEWS_DOC, "회사 KT");
        when(news.list("KT", "kt 요금")).thenReturn(List.of(item));

        assertThat(service.list(List.of("news"), "KT", "kt 요금")).containsExactly(item);
        verifyNoInteractions(versions);
    }

    @Test
    void 종류가_없거나_섞이면_공용_문서_다음에_뉴스를_붙인다() {
        DocumentListItem item = new DocumentListItem(NEWS_DOC, "");
        when(news.list(null, null)).thenReturn(List.of(item));

        assertThat(service.list(null, null, null)).extracting(DocumentListItem::doc)
                .extracting(d -> d.kind()).containsExactly("dart", "prelim", "ir", "news");
        assertThat(service.list(List.of("dart", "news"), null, null)).extracting(i -> i.doc().kind())
                .containsExactly("dart", "news");
        assertThat(service.list(List.of("dart"), null, null)).extracting(i -> i.doc().kind()).containsExactly("dart");
        verify(news, times(2)).list(null, null);
    }

    static final NewsDocumentResponse NEWS_DOC = new NewsDocumentResponse("news:1111111111111111", "news", "KT",
            "통신 요금 인하", "방송사", LocalDate.of(2025, 7, 1), "요금 경쟁", List.of(), List.of(),
            "https://news.example/1", false, null, false);

    private List<Long> ids(List<String> kinds, String company, String q) {
        return service.list(kinds, company, q).stream().map(DocumentListItem::doc)
                .map(d -> ((DocumentResponse) d).id()).toList();
    }

    private static DocumentVersion document(Long id, String type, String company, String title, String key, String published) {
        Document document = Document.publicOf(company, type, title, key);
        ReflectionTestUtils.setField(document, "id", id);
        return DocumentVersion.publicOf(document, 1L, 1, LocalDate.parse(published), "출처", key + "@f1", null);
    }
}
