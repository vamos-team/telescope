package com.telescope.research.company.dto;

import com.telescope.research.company.entity.CompanyIrLink;

import java.time.LocalDate;
import java.time.LocalDateTime;

/**
 * IR 링크 하나(#914).
 *
 * @param fiscalPeriod  분기(예: 2025Q3). 수정·지우기 경로 키
 * @param url           IR PDF 주소
 * @param publishedDate 발표일
 * @param updatedAt     마지막으로 바뀐 시각
 * @param updatedBy     마지막으로 바꾼 관리자
 */
public record CompanyIrLinkResponse(String fiscalPeriod, String url, LocalDate publishedDate, LocalDateTime updatedAt,
                                    Long updatedBy) {

    /** 엔티티를 응답으로 바꾼다. */
    public static CompanyIrLinkResponse from(CompanyIrLink link) {
        return new CompanyIrLinkResponse(link.getFiscalPeriod(), link.getUrl(), link.getPublishedDate(),
                link.getUpdatedAt(), link.getUpdatedBy());
    }
}
