package com.telescope.research.company.dto;

import java.util.List;

/**
 * 관리자 회사 수정 요청(#902, {@code PATCH /api/v1/companies/{corpCode}}). 비운 칸({@code null})은 바꾸지 않는다.
 * DART 고유번호·짧은 이름은 바꿀 수 없어 받지 않는다.
 *
 * @param name         정식 이름
 * @param stockCode    종목코드. 빈 글자({@code ""})면 비상장으로 바꾼다
 * @param aliases      검색 별칭(목록 전체를 바꾼다)
 * @param newsQueries  뉴스 검색어(목록 전체를 바꾼다)
 * @param enabled      켜기·끄기. 끈 회사는 다음 적재부터 빠진다
 * @param displayOrder 목록 순서(1 이상)
 * @param industry     업종 코드(#917)
 */
public record CompanyUpdateRequest(String name, String stockCode, List<String> aliases, List<String> newsQueries,
                                   Boolean enabled, Integer displayOrder, String industry) {

    /** 업종 없이 만든다(업종은 바꾸지 않음). */
    public CompanyUpdateRequest(String name, String stockCode, List<String> aliases, List<String> newsQueries,
                                Boolean enabled, Integer displayOrder) {
        this(name, stockCode, aliases, newsQueries, enabled, displayOrder, null);
    }
}
