package com.telescope.research.document.dto;

/**
 * 문서 목록의 한 줄(프론트 명세 5.1).
 *
 * @param doc 문서
 * @param why 검색어와 맞은 이유(예: {@code 회사 SKT · 제목: 1분기}). 검색어가 없으면 빈 값
 */
public record DocumentListItem(DocumentResponse doc, String why) {
}
