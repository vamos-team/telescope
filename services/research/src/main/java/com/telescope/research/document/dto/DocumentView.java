package com.telescope.research.document.dto;

import java.time.LocalDate;

/**
 * 화면의 {@code Doc} 한 건(프론트 명세 5.1). 공용·업로드 문서({@link DocumentResponse}, 숫자 ID)와
 * 뉴스({@link NewsDocumentResponse}, {@code news:{articleId}})가 같은 자리에 나온다.
 * 응답 JSON은 실제 구현의 필드를 그대로 쓴다.
 */
public sealed interface DocumentView permits DocumentResponse, NewsDocumentResponse {

    /** 종류({@code dart, ir, prelim, ar, news, internal}). */
    String kind();

    /** 회사. */
    String company();

    /** 제목. */
    String title();

    /** 출처(언론사·DART 전자공시 등). */
    String publisher();

    /** 발행일. */
    LocalDate date();

    /** 사용자가 올린 문서인지. */
    boolean uploaded();
}
