package com.telescope.research.analysis.entity;

import com.telescope.common.entity.BaseTimeEntity;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * 분석에 허용한 문서 버전 하나(시작할 때 고정한 스냅샷). 이후 문서가 늘어도 이 분석의 범위는 바뀌지 않는다.
 * 결과의 문서 근거 {@code doc:{id}}는 이 목록의 {@code documentVersionId}로 확인한다(C10). 스키마는 V6.
 */
@Getter
@Entity
@Table(name = "analysis_run_document")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class AnalysisRunDocument extends BaseTimeEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false)
    private Long analysisRunId;

    @Column(nullable = false)
    private Long documentVersionId;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private Role role;

    private AnalysisRunDocument(Long analysisRunId, Long documentVersionId, Role role) {
        this.analysisRunId = analysisRunId;
        this.documentVersionId = documentVersionId;
        this.role = role;
    }

    /** 분석에 허용한 문서 버전을 만든다. */
    public static AnalysisRunDocument of(Long analysisRunId, Long documentVersionId, Role role) {
        return new AnalysisRunDocument(analysisRunId, documentVersionId, role);
    }

    /** 이번 분석에서 문서가 맡은 역할. */
    public enum Role {
        /** 검토 대상 예산서(최대 1개, MVP에서는 지정 방법이 없어 쓰지 않는다) */
        BUDGET,
        /** 근거자료 */
        EVIDENCE
    }
}
