package com.telescope.research.company.dto;

import com.telescope.research.company.entity.Industry;

/**
 * 고를 수 있는 업종 하나(#917, {@code GET /api/v1/companies/industries}).
 *
 * @param code 업종 코드(예: TELECOM). 추가·수정 요청의 {@code industry}에 넣는다
 * @param name 업종 이름(예: 통신)
 */
public record IndustryResponse(String code, String name) {

    /** 업종을 응답으로 바꾼다. */
    public static IndustryResponse from(Industry industry) {
        return new IndustryResponse(industry.name(), industry.label());
    }
}
