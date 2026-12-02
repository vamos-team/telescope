package com.telescope.research.document.dto;

import java.time.LocalDate;

/**
 * 등록을 마친 공용 문서 버전과 그 판에서의 종료일. datasync가 판별 문서 목록에 넣는다(#288).
 *
 * @param documentVersionId 문서 버전 번호
 * @param validTo           이 판에서의 종료일. 없으면 {@code null}
 */
public record RegisteredPublicDocument(Long documentVersionId, LocalDate validTo) {
}
