package com.telescope.research.infra.retrieval.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.telescope.research.document.dto.NewsDocumentResponse;

import java.util.List;

/**
 * retrieval 화면 뉴스 검색 응답(#611, {@code docs/ai/api-spec.md} 3.9). 화면에 넘기지 않는 필드
 * ({@code publishedAt}, {@code hasBody})는 읽지 않는다.
 *
 * @param data    찾은 기사. 발행 최신순
 * @param total   조건에 맞는 전체 건수
 * @param dataset 조회한 판
 */
@JsonIgnoreProperties(ignoreUnknown = true)
public record NewsSearchResult(List<Hit> data, Integer total, DatasetResponse dataset) {

    /** 기사 한 건과 찾은 이유. */
    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Hit(NewsDocumentResponse doc, String why) {
    }
}
