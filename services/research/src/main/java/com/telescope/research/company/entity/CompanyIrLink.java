package com.telescope.research.company.entity;

import com.telescope.common.entity.BaseTimeEntity;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

import java.time.LocalDate;
import java.time.LocalDateTime;

/**
 * 회사·분기별 IR 자료 링크(#914, {@code docs/backend/company-master.md} 6장). 관리자가 넣고, 적재 요청의 {@code irLinks}로
 * 넘겨 ingestion-worker의 링크 수집기(#915)가 PDF를 받는다. 회사·분기마다 하나다.
 */
@Getter
@Entity
@Table(name = "company_ir_link")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class CompanyIrLink extends BaseTimeEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    /** 회사 내부 번호. */
    @Column(nullable = false, updatable = false)
    private Long companyId;

    /** 분기(예: 2025Q3). 만든 뒤 바꾸지 않는다(다른 분기는 새 링크로 넣는다). */
    @Column(nullable = false, updatable = false, length = 6)
    private String fiscalPeriod;

    /** IR PDF 주소(http·https). 바꾸면 수집기가 다시 받는다. */
    @Column(nullable = false, length = 2048)
    private String url;

    /** 발표일. 수집기가 문서 발행일로 그대로 쓴다(기준 시점 필터). */
    @Column(nullable = false)
    private LocalDate publishedDate;

    /** 만든 관리자. */
    @Column(updatable = false)
    private Long createdBy;

    /** 마지막으로 바꾼 관리자. */
    private Long updatedBy;

    /** 지금 주소를 넣은 시각(#945). 이 시각보다 먼저 보낸 적재의 결과는 예전 주소의 것이라 반영하지 않는다. */
    private LocalDateTime urlSetAt;

    /** 마지막 수집 결과(#945): {@code OK}·{@code FAILED}. 지금 주소로 아직 받아 보지 않았으면 null. */
    @Column(length = 10)
    private String lastStatus;

    /** 마지막 실패 이유(수집기 reason 원문, 예: not_pdf). 성공이면 null. */
    @Column(length = 200)
    private String lastReason;

    /** 마지막 결과를 반영한 시각. */
    private LocalDateTime lastTriedAt;

    /** 마지막 결과를 낸 적재 실행 번호. */
    private Long lastDataSyncRunId;

    /** 새 링크를 만든다. 값 검증은 서비스가 먼저 한다. */
    public static CompanyIrLink create(Long companyId, String fiscalPeriod, String url, LocalDate publishedDate, Long by,
                                       LocalDateTime now) {
        CompanyIrLink link = new CompanyIrLink();
        link.urlSetAt = now;
        link.companyId = companyId;
        link.fiscalPeriod = fiscalPeriod;
        link.url = url;
        link.publishedDate = publishedDate;
        link.createdBy = by;
        link.updatedBy = by;
        return link;
    }

    /** 주소를 바꾼다. 새 주소는 아직 받아 보지 않았으므로 마지막 결과를 지운다(#945). */
    public void changeUrl(String url, Long by, LocalDateTime now) {
        if (!url.equals(this.url)) {
            this.urlSetAt = now;
            this.lastStatus = null;
            this.lastReason = null;
            this.lastTriedAt = null;
            this.lastDataSyncRunId = null;
        }
        this.url = url;
        this.updatedBy = by;
    }

    /** 적재 결과를 마지막 결과로 남긴다(#945). 실패 이유는 200자까지. */
    public void recordResult(boolean ok, String reason, Long dataSyncRunId, LocalDateTime now) {
        this.lastStatus = ok ? "OK" : "FAILED";
        this.lastReason = ok || reason == null ? null : reason.substring(0, Math.min(reason.length(), 200));
        this.lastTriedAt = now;
        this.lastDataSyncRunId = dataSyncRunId;
    }

    /** 발표일을 바꾼다. */
    public void changePublishedDate(LocalDate publishedDate, Long by) {
        this.publishedDate = publishedDate;
        this.updatedBy = by;
    }
}
