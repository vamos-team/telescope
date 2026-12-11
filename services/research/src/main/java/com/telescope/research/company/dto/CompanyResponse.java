package com.telescope.research.company.dto;

import com.telescope.research.company.service.CompanyInfo;

/**
 * 화면에 주는 회사 한 곳(#899, {@code GET /api/v1/companies}). DART 고유번호·별칭은 화면이 쓰지 않아 넣지 않는다.
 *
 * @param shortName 회사 키(예: SKT). 문서·분석의 {@code company} 값과 같다
 * @param name      정식 이름
 * @param stockCode 종목코드. 비상장이면 null
 * @param listed    상장사인지. 예측모델·대시보드는 상장사만 고를 수 있다
 * @param industry     업종 코드(#917, 예: TELECOM)
 * @param industryName 업종 이름(예: 통신)
 */
public record CompanyResponse(String shortName, String name, String stockCode, boolean listed, String industry,
                              String industryName) {

    /** 회사 값을 응답으로 바꾼다. */
    public static CompanyResponse from(CompanyInfo company) {
        return new CompanyResponse(company.shortName(), company.name(), company.stockCode(), company.listed(),
                company.industry().name(), company.industry().label());
    }
}
