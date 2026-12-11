package com.telescope.research.company.dto;

import java.util.List;

/**
 * 관리자 회사 추가 요청(#902, {@code POST /api/v1/companies}). 형식 검증은 서비스가 한다(한 곳에서 같은 문구로 답하려고).
 *
 * @param corpCode    DART 고유번호(숫자 8자리). 만든 뒤 바꿀 수 없다
 * @param shortName   화면·데이터의 회사 키(예: SKT). 만든 뒤 바꿀 수 없다
 * @param name        정식 이름
 * @param stockCode   종목코드(숫자 6자리). 비상장이면 비운다
 * @param aliases     검색 별칭
 * @param newsQueries 뉴스 검색어. 비면 수집기가 정식 이름을 쓴다
 * @param industry    업종 코드(#917, 업종 목록 API의 {@code code}). 비우면 기본 업종(통신)
 */
public record CompanyCreateRequest(String corpCode, String shortName, String name, String stockCode, List<String> aliases,
                                   List<String> newsQueries, String industry) {

    /** 업종 없이 만든다(기본 업종). */
    public CompanyCreateRequest(String corpCode, String shortName, String name, String stockCode, List<String> aliases,
                                List<String> newsQueries) {
        this(corpCode, shortName, name, stockCode, aliases, newsQueries, null);
    }
}
