package com.telescope.research.filing.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonInclude;

/**
 * 주석 번호로 찾은 주석 표 하나. 내용은 {@code tableId}로 다시 조회한다(#418).
 *
 * @param source {@code xbrl}(검산한 공시 표) 또는 {@code doc}(검산하지 않은 원문 표, {@link FilingDocumentTable}로 연다)
 * @param origin 원문 표를 읽은 방법({@code code}, {@code vlm}). 공시 표는 없다
 */
@JsonIgnoreProperties(ignoreUnknown = true)
public record FilingNoteTable(String tableId, String title, String noteNo, String basis,
                              @JsonInclude(JsonInclude.Include.NON_NULL) String source,
                              @JsonInclude(JsonInclude.Include.NON_NULL) String origin) {
}
