package com.telescope.research.filing.dto;

import java.time.LocalDate;
import java.util.List;

/**
 * 공용 문서 내용 검색 결과(#539). 조각마다 research 문서 번호를 붙여 {@code GET /api/v1/documents/{id}}·{@code /units}로
 * 바로 열 수 있게 한다.
 *
 * @param asOfDate         이 날짜까지 발행된 문서에서 찾았다(공개 조회라 오늘)
 * @param hits             가까운 조각 순
 * @param missingDocuments 허용됐지만 검색 저장소에 조각이 없는 문서 수(적재 중이거나 실패). 내부 키는 싣지 않는다
 */
public record DocumentSearchResponse(LocalDate asOfDate, List<Hit> hits, int missingDocuments) {

    /**
     * 조각 하나.
     *
     * @param documentId        research 문서 번호
     * @param documentVersionId 문서 버전 번호
     * @param documentKey       공용 문서 키(예: {@code dart:20260310000123}, {@code ir:00159023:2025Q4})
     * @param company           회사
     * @param docType           문서 종류(예: {@code DART}, {@code IR})
     * @param period            보고 기간(있으면)
     * @param publishedDate     발행일
     * @param unitId            원문 단위({@code /units/{unitId}}로 본문을 연다)
     * @param page              쪽(IR)
     * @param section           절 제목(공시)
     * @param tableIds          조각 안의 원문 표 번호({@code GET /api/v1/filings/document-tables/{tableId}})
     * @param text              조각 본문
     * @param score             가까운 정도(1에 가까울수록 가깝다)
     */
    public record Hit(Long documentId, Long documentVersionId, String documentKey, String company, String docType,
                      String period, LocalDate publishedDate, String unitId, Integer page, String section,
                      List<String> tableIds, String text, double score) {
    }
}
