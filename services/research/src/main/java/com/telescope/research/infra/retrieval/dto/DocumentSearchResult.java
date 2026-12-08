package com.telescope.research.infra.retrieval.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

import java.util.List;

/**
 * retrieval 문서 검색 응답(#539, {@code POST /internal/v1/documents/search}). MCP 도구 {@code search_documents}의
 * 결과({@code DocumentHits})를 camelCase로 옮긴 모양이다. 계약은 {@code docs/backend/filing.md} "#539" 절.
 */
@JsonIgnoreProperties(ignoreUnknown = true)
public record DocumentSearchResult(String asOfDate, List<Hit> hits, List<Ref> missingDocuments, DatasetResponse dataset) {

    /** 조각 하나. */
    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Hit(String documentVersionId, String docVersion, String documentKey, String company, String docType,
                      String period, String publishedDate, String unitId, Integer page, String section,
                      List<String> tableIds, String text, Double score) {
    }

    /** 허용됐지만 저장소에 없는 문서. */
    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Ref(String documentVersionId, String docVersion) {
    }
}
