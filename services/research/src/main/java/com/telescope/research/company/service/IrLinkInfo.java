package com.telescope.research.company.service;

import java.time.LocalDate;

/**
 * 회사의 IR 링크 하나의 읽기 전용 값(#914). 적재 요청의 {@code irLinks}가 된다.
 *
 * @param fiscalPeriod  분기(예: 2025Q3)
 * @param url           IR PDF 주소
 * @param publishedDate 발표일
 */
public record IrLinkInfo(String fiscalPeriod, String url, LocalDate publishedDate) {
}
