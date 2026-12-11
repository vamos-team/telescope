package com.telescope.research.company.dto;

/**
 * IR 링크 추가·수정 요청(#914). 형식 검증은 서비스가 한다. 수정에서 비운 칸({@code null})은 바꾸지 않는다.
 *
 * @param fiscalPeriod  분기(예: 2025Q3). 추가에서만 받는다(경로의 분기를 바꾸지 않는다)
 * @param url           IR PDF 주소(http·https, 2,048자 이하)
 * @param publishedDate 발표일(yyyy-MM-dd). 기준 시점 필터에 쓰여 필수다
 */
public record CompanyIrLinkRequest(String fiscalPeriod, String url, String publishedDate) {
}
