package com.telescope.research.company.service;

import com.telescope.research.company.entity.Company;
import com.telescope.research.company.entity.Industry;

import java.util.List;

/**
 * 회사 한 곳의 읽기 전용 값(#899). 엔티티를 서비스 밖으로 내보내지 않고, 테스트가 DB 없이 목록을 만들 때도 쓴다.
 *
 * @param corpCode  DART 고유번호
 * @param shortName 화면·저장 데이터의 회사 키(예: SKT)
 * @param name      정식 이름
 * @param stockCode 종목코드. 비상장이면 null
 * @param aliases     검색 별칭(짧은 이름 제외)
 * @param newsQueries 뉴스 검색어(#902). 비면 수집기가 정식 이름을 쓴다
 * @param enabled     적재·화면 대상인지
 * @param industry    업종(#917). 비우면 {@link Industry#DEFAULT}
 */
public record CompanyInfo(String corpCode, String shortName, String name, String stockCode, List<String> aliases,
                          List<String> newsQueries, boolean enabled, Industry industry) {

    public CompanyInfo {
        aliases = aliases == null ? List.of() : List.copyOf(aliases);
        newsQueries = newsQueries == null ? List.of() : List.copyOf(newsQueries);
        industry = industry == null ? Industry.DEFAULT : industry;
    }

    /** 업종 없이 만든다(업종을 쓰지 않는 테스트, 기본 업종). */
    public CompanyInfo(String corpCode, String shortName, String name, String stockCode, List<String> aliases,
                       List<String> newsQueries, boolean enabled) {
        this(corpCode, shortName, name, stockCode, aliases, newsQueries, enabled, Industry.DEFAULT);
    }

    /** 뉴스 검색어 없이 만든다(뉴스 검색어를 쓰지 않는 테스트). */
    public CompanyInfo(String corpCode, String shortName, String name, String stockCode, List<String> aliases,
                       boolean enabled) {
        this(corpCode, shortName, name, stockCode, aliases, List.of(), enabled);
    }

    /** 엔티티를 값으로 바꾼다. */
    public static CompanyInfo from(Company company) {
        return new CompanyInfo(company.getCorpCode(), company.getShortName(), company.getName(), company.getStockCode(),
                company.getAliases(), company.getNewsQueries(), company.isEnabled(), company.getIndustry());
    }

    /** 상장사인지(종목코드가 있음). 예측모델·대시보드처럼 상장사만 쓰는 기능이 고른다. */
    public boolean listed() {
        return stockCode != null && !stockCode.isBlank();
    }
}
