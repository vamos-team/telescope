package com.telescope.research.filing.service;

import com.telescope.common.exception.ErrorCode;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.AnalysisDocument;
import com.telescope.research.document.service.DocumentService;
import com.telescope.research.filing.dto.DocumentSearchQuery;
import com.telescope.research.filing.dto.DocumentSearchResponse;
import com.telescope.research.infra.retrieval.RetrievalClient;
import com.telescope.research.infra.retrieval.RetrievalVersion;
import com.telescope.research.infra.retrieval.dto.DatasetResponse;
import com.telescope.research.infra.retrieval.dto.DocumentSearchResult;
import org.junit.jupiter.api.Test;

import java.time.Clock;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

/** 공용 문서 내용 검색(#539): 판·허용 문서·기준 시점을 서버가 정하고, 허용 목록 밖 조각은 버린다. */
class DocumentSearchServiceTest {

    private static final LocalDate TODAY = LocalDate.of(2026, 12, 7);
    private final DataSyncService dataSync = mock(DataSyncService.class);
    private final DocumentService documents = mock(DocumentService.class);
    private final RetrievalClient retrieval = mock(RetrievalClient.class);
    private final DocumentSearchService service = new DocumentSearchService(dataSync, documents, retrieval,
            Clock.fixed(Instant.parse("2026-12-07T03:00:00Z"), ZoneId.of("Asia/Seoul")));

    private DataVersion active(String embed) {
        DataVersion v = mock(DataVersion.class);
        when(v.getId()).thenReturn(7L);
        when(v.getFilePath()).thenReturn("duckdb/finance-7.duckdb");
        when(v.getEmbed()).thenReturn(embed);
        when(dataSync.activeVersion()).thenReturn(Optional.of(v));
        return v;
    }

    private static DocumentSearchResult.Hit hit(String versionId) {
        return new DocumentSearchResult.Hit(versionId, "ir:00159023:2025Q4@a1", "ir:00159023:2025Q4", "SKT", "IR",
                "2025Q4", "2026-02-05", "p3", 3, null, List.of("ir:00159023:2025Q4:t1"), "해킹 대응 비용", 0.82);
    }

    @Test
    void 활성_판의_공용_문서만_오늘_기준으로_넘기고_조각에_문서_번호를_붙인다() {
        active("model@rev");
        when(documents.publicDocuments(7L, TODAY)).thenReturn(List.of(
                new AnalysisDocument(41L, 88L, "SKT", LocalDate.of(2026, 2, 5), "ir:00159023:2025Q4@a1"),
                new AnalysisDocument(42L, 89L, "KT", LocalDate.of(2026, 2, 6), null)));  // 내용 버전 없는 문서는 뺀다
        when(retrieval.searchDocuments(any(), anyString(), any(), anyString(), anyInt(), any(), any())).thenReturn(
                new DocumentSearchResult("2026-12-07", List.of(hit("88"), hit("999"), staleHit("88")),
                        List.of(new DocumentSearchResult.Ref("90", "dart:1@x")), new DatasetResponse(null, null, 7L)));

        DocumentSearchResponse response = service.search(new DocumentSearchQuery("  해킹 비용  ", null, " SKT "));

        verify(retrieval).searchDocuments(new RetrievalVersion(7L, "duckdb/finance-7.duckdb"), "model@rev", TODAY,
                "해킹 비용", DocumentSearchQuery.DEFAULT_LIMIT, "SKT",
                List.of(new RetrievalClient.SearchDocument("88", "ir:00159023:2025Q4@a1")));
        assertThat(response.asOfDate()).isEqualTo(TODAY);
        // 허용 목록 밖(999)과 번호는 같지만 지난 내용 버전(88@a0)의 조각은 버린다
        assertThat(response.hits()).singleElement().satisfies(h -> {
            assertThat(h.documentId()).isEqualTo(41L);
            assertThat(h.documentVersionId()).isEqualTo(88L);
            assertThat(h.unitId()).isEqualTo("p3");
            assertThat(h.publishedDate()).isEqualTo(LocalDate.of(2026, 2, 5));
            assertThat(h.tableIds()).containsExactly("ir:00159023:2025Q4:t1");
        });
        assertThat(response.missingDocuments()).isEqualTo(1);
    }

    private static DocumentSearchResult.Hit staleHit(String versionId) {
        return new DocumentSearchResult.Hit(versionId, "ir:00159023:2025Q4@a0", "ir:00159023:2025Q4", "SKT", "IR",
                "2025Q4", "2026-02-05", "p3", 3, null, List.of(), "지난 판 본문", 0.9);
    }

    @Test
    void 질문은_앞뒤_공백을_지운_뒤_길이를_본다() {
        assertThat(new DocumentSearchQuery("  " + "가".repeat(200) + "  ", null, null).q()).hasSize(200);
        assertThat(new DocumentSearchQuery(null, null, null).q()).isNull();
    }

    @Test
    void 허용_문서가_없으면_retrieval을_부르지_않고_빈_결과다() {
        active("model@rev");
        when(documents.publicDocuments(eq(7L), any())).thenReturn(List.of());

        DocumentSearchResponse response = service.search(new DocumentSearchQuery("해킹", 5, null));

        assertThat(response.hits()).isEmpty();
        verifyNoInteractions(retrieval);
    }

    @Test
    void 활성_판이_없거나_문서_임베딩이_없으면_F002이고_다른_판으로_찾지_않는다() {
        when(dataSync.activeVersion()).thenReturn(Optional.empty());
        assertThatThrownBy(() -> service.search(new DocumentSearchQuery("해킹", null, null)))
                .extracting("errorCode").isEqualTo(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);

        active(null);
        assertThatThrownBy(() -> service.search(new DocumentSearchQuery("해킹", null, null)))
                .extracting("errorCode").isEqualTo(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
        verifyNoInteractions(documents, retrieval);
    }

    @Test
    void 공백뿐인_문장은_C001() {
        assertThatThrownBy(() -> service.search(new DocumentSearchQuery("   ", null, null)))
                .extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT);
        verifyNoInteractions(dataSync, retrieval);
    }
}
