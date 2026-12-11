package com.telescope.research.analystinsight.dto;

/**
 * 관리자 실행 요청(#669, api-spec.md 7.11). 둘 다 비우면 켜진 상장사(회사 표, #899) × 설정한 연도 전체를 만든다.
 *
 * @param company 회사. 비우면 켜진 상장사 모두
 * @param year    연도. 비우면 설정한 연도 모두
 */
public record AnalystInsightGenerateRequest(String company, Integer year) {
}
