package com.telescope.research.company.dto;

import com.telescope.research.company.entity.Company;

import java.time.LocalDateTime;
import java.util.List;

/**
 * 관리자가 보는 회사 한 곳(#902). 화면용 {@link CompanyResponse}보다 칸이 많다(꺼진 회사·고유번호·별칭·검색어 포함).
 *
 * @param corpCode     DART 고유번호(수정 경로 키)
 * @param shortName    회사 키
 * @param name         정식 이름
 * @param stockCode    종목코드. 비상장이면 null
 * @param listed       상장사인지
 * @param aliases      검색 별칭
 * @param newsQueries  뉴스 검색어
 * @param industry     업종 코드(#917, 예: TELECOM)
 * @param industryName 업종 이름(예: 통신)
 * @param enabled      적재·화면 대상인지
 * @param displayOrder 목록 순서
 * @param updatedAt    마지막으로 바뀐 시각
 * @param updatedBy    마지막으로 바꾼 관리자. 마이그레이션이 넣은 행은 null
 */
public record CompanyAdminResponse(String corpCode, String shortName, String name, String stockCode, boolean listed,
                                   List<String> aliases, List<String> newsQueries, String industry, String industryName,
                                   boolean enabled, int displayOrder,
                                   LocalDateTime updatedAt, Long updatedBy) {

    /** 엔티티를 응답으로 바꾼다. */
    public static CompanyAdminResponse from(Company c) {
        boolean listed = c.getStockCode() != null && !c.getStockCode().isBlank();
        return new CompanyAdminResponse(c.getCorpCode(), c.getShortName(), c.getName(), c.getStockCode(), listed,
                c.getAliases(), c.getNewsQueries(), c.getIndustry().name(), c.getIndustry().label(), c.isEnabled(), c.getDisplayOrder(), c.getUpdatedAt(), c.getUpdatedBy());
    }
}
