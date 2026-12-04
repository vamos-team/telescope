package com.telescope.research.filing.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

/** 주석 번호로 찾은 주석 표 하나. 내용은 {@code tableId}로 다시 조회한다(#418). */
@JsonIgnoreProperties(ignoreUnknown = true)
public record FilingNoteTable(String tableId, String title, String noteNo, String basis) {
}
