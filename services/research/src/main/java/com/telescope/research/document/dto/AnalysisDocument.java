package com.telescope.research.document.dto;

import java.time.LocalDate;

/**
 * 분석 근거로 허용할 문서 버전 하나(문서 기능이 분석 기능에 넘기는 값).
 *
 * @param documentId        문서 번호. ai가 캔버스 문서 카드({@code docId})와 잇는 데 쓴다
 * @param documentVersionId 문서 버전 번호. 근거 ID {@code doc:{id}}의 {@code id}다(C10)
 * @param company           회사(없을 수 있음)
 * @param publishedDate     발행일
 * @param docVersion        공용 문서의 내용 버전 {@code 문서 키@지문}(#288). 업로드 문서는 {@code null}
 */
public record AnalysisDocument(
        Long documentId,
        Long documentVersionId,
        String company,
        LocalDate publishedDate,
        String docVersion
) {
}
