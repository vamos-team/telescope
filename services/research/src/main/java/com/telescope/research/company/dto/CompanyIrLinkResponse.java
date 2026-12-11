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
 * @param lastStatus    마지막 수집 결과(#945): {@code OK}·{@code FAILED}. 지금 주소로 아직 받아 보지 않았으면 null
 * @param lastReason    실패 이유(수집기 원문): {@code not_pdf}(PDF가 아님), {@code download:<예외>}(받기 실패), 형식 오류
 * @param lastTriedAt   마지막 결과를 반영한 시각
 */
public record CompanyIrLinkResponse(String fiscalPeriod, String url, LocalDate publishedDate, LocalDateTime updatedAt,
                                    Long updatedBy, String lastStatus, String lastReason, LocalDateTime lastTriedAt) {

    /** 수집 결과 없이 만든다. */
    public CompanyIrLinkResponse(String fiscalPeriod, String url, LocalDate publishedDate, LocalDateTime updatedAt,
                                 Long updatedBy) {
        this(fiscalPeriod, url, publishedDate, updatedAt, updatedBy, null, null, null);
    }

    /** 엔티티를 응답으로 바꾼다. */
    public static CompanyIrLinkResponse from(CompanyIrLink link) {
        return new CompanyIrLinkResponse(link.getFiscalPeriod(), link.getUrl(), link.getPublishedDate(),
                link.getUpdatedAt(), link.getUpdatedBy(), link.getLastStatus(), link.getLastReason(),
                link.getLastTriedAt());
    }
}
