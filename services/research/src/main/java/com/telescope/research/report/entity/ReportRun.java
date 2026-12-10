package com.telescope.research.report.entity;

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
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import java.util.Objects;

/**
 * 보고서 하나의 묶음 하나에 대한 실행(#830). 작업 하나가 묶음 하나를 맡는다(ai-contract 2.21). 다시 확인한 결과를 한 번 저장한다.
 */
@Getter
@Entity
@Table(name = "report_run")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class ReportRun extends BaseTimeEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false)
    private Long reportId;

    /** 요청 묶음 차례(0부터). */
    @Column(nullable = false)
    private Integer bundleIndex;

    /** 묶음 키(정렬한 카드 ID를 줄바꿈으로 이은 글의 SHA-256 소문자 16진수). */
    @Column(nullable = false, length = 64)
    private String bundleKey;

    @Column(nullable = false)
    private String bundleName;

    /** 묶음 카드 ID JSON 목록(스냅샷 차례). */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private String bundleCardIds;

    @Column(nullable = false)
    private Long jobId;

    /** 다시 확인한 결과 JSON. 작업이 끝나기 전에는 비어 있다. */
    @JdbcTypeCode(SqlTypes.JSON)
    private String result;

    private ReportRun(Long reportId, Integer bundleIndex, String bundleKey, String bundleName, String bundleCardIds,
                      Long jobId) {
        this.reportId = reportId;
        this.bundleIndex = bundleIndex;
        this.bundleKey = bundleKey;
        this.bundleName = bundleName;
        this.bundleCardIds = bundleCardIds;
        this.jobId = jobId;
    }

    /** 묶음 하나의 실행을 시작한다. */
    public static ReportRun start(Long reportId, int bundleIndex, String bundleKey, String bundleName,
                                  String bundleCardIds, Long jobId) {
        return new ReportRun(Objects.requireNonNull(reportId), bundleIndex, Objects.requireNonNull(bundleKey),
                Objects.requireNonNull(bundleName), Objects.requireNonNull(bundleCardIds), Objects.requireNonNull(jobId));
    }

    /**
     * 다시 확인한 결과를 저장한다. 한 번만 부른다.
     *
     * @throws IllegalStateException 이미 결과가 있을 때
     */
    public void complete(String resultJson) {
        if (this.result != null) {
            throw new IllegalStateException("보고서 결과가 이미 있습니다: reportRunId=" + id);
        }
        this.result = Objects.requireNonNull(resultJson);
    }
}
