package com.telescope.research.infra.retrieval.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

/** version은 적재기 버전, dataVersionId는 이번 조회에 사용한 DuckDB 파일의 판 번호다. */
@JsonIgnoreProperties(ignoreUnknown = true)
public record DatasetResponse(String version, String loadedAt, Long dataVersionId) {
}
