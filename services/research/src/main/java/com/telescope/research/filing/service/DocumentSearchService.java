package com.telescope.research.filing.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.AnalysisDocument;
import com.telescope.research.document.service.DocumentService;
import com.telescope.research.filing.dto.DocumentSearchQuery;
import com.telescope.research.filing.dto.DocumentSearchResponse;
import com.telescope.research.infra.retrieval.RetrievalClient;
import com.telescope.research.infra.retrieval.RetrievalVersion;
import com.telescope.research.infra.retrieval.dto.DocumentSearchResult;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.time.Clock;
import java.time.LocalDate;
import java.time.format.DateTimeParseException;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;

/**
 * 공용 문서(IR 자료·공시 원문) 내용 검색(#539). 공시 검색({@link FilingService#search})과 같은 흐름으로, 활성 판과
 * 그 판의 공용 문서 목록을 서버가 정해 retrieval에 넘긴다. 사용자가 올린 문서는 넣지 않는다.
 *
 * <p>허용 문서가 없으면 retrieval을 부르지 않고 빈 결과를 돌려준다. 전체 문서로 되돌리지 않는다(루트 {@code AGENTS.md} 4장).
 * 기준 시점은 공개 조회라 오늘이다(그 날까지 발행된 문서).
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class DocumentSearchService {

    private final DataSyncService dataSync;
    private final DocumentService documents;
    private final RetrievalClient retrieval;
    private final Clock clock;

    /**
     * 질문 문장과 가까운 문서 조각을 찾는다.
     *
     * @throws BusinessException 문장이 공백뿐이면 {@code C001}, 활성 판이 없거나 그 판에 문서 임베딩이 없거나
     *                           retrieval이 답하지 못하면 {@code F002}
     */
    public DocumentSearchResponse search(DocumentSearchQuery query) {
        String q = query.q().strip();
        if (q.isEmpty()) {
            throw new BusinessException(ErrorCode.INVALID_INPUT);
        }
        DataVersion active = dataSync.activeVersion()
                .orElseThrow(() -> new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE));
        if (active.getEmbed() == null || active.getEmbed().isBlank()) {
            // 문서 적재가 없던 판이라 조각을 만든 모델이 없다. 다른 판으로 대신 찾지 않는다
            throw new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
        }
        LocalDate asOfDate = LocalDate.now(clock);
        Map<String, AnalysisDocument> allowed = new LinkedHashMap<>();
        documents.publicDocuments(active.getId(), asOfDate).stream()
                .filter(d -> d.docVersion() != null)
                .forEach(d -> allowed.put(d.documentVersionId().toString(), d));
        if (allowed.isEmpty()) {
            return new DocumentSearchResponse(asOfDate, List.of(), 0);
        }
        DocumentSearchResult result = retrieval.searchDocuments(
                new RetrievalVersion(active.getId(), active.getFilePath()), active.getEmbed(), asOfDate, q,
                query.limitOrDefault(), query.corpCodeOrNull(),
                allowed.values().stream().map(d -> new RetrievalClient.SearchDocument(
                        d.documentVersionId().toString(), d.docVersion())).toList());
        List<DocumentSearchResponse.Hit> hits = result.hits().stream()
                .map(h -> hit(h, allowed.get(h.documentVersionId())))
                .filter(Objects::nonNull)
                .toList();
        return new DocumentSearchResponse(asOfDate, hits, result.missingDocuments().size());
    }

    /**
     * 허용 목록에 없는 문서 조각은 버린다(retrieval이 범위를 넓혀도 내보내지 않는다). 문서 버전 번호가 같아도 내용 버전이
     * 허용한 것과 다르면(지난 판의 조각) 버린다.
     */
    private static DocumentSearchResponse.Hit hit(DocumentSearchResult.Hit h, AnalysisDocument document) {
        if (document == null || !document.docVersion().equals(h.docVersion())) {
            log.warn("허용 목록 밖 문서 조각을 버렸다: documentVersionId={}", h.documentVersionId());
            return null;
        }
        LocalDate published;
        try {
            published = h.publishedDate() == null ? document.publishedDate() : LocalDate.parse(h.publishedDate());
        } catch (DateTimeParseException e) {
            published = document.publishedDate();
        }
        return new DocumentSearchResponse.Hit(document.documentId(), document.documentVersionId(), h.documentKey(),
                h.company() != null ? h.company() : document.company(), h.docType(), h.period(), published,
                h.unitId(), h.page(), h.section(), h.tableIds() == null ? List.of() : List.copyOf(h.tableIds()),
                h.text(), h.score() == null ? 0 : h.score());
    }
}
