package com.telescope.research.document.entity;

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

/**
 * 공용 문서 버전의 전체 요약. 고치지 않고, 요약 버전(프롬프트·모델)이 달라지면 새 줄을 쌓는다.
 */
@Getter
@Entity
@Table(name = "document_summary")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class DocumentSummary extends BaseTimeEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false)
    private Long documentVersionId;

    @Column(nullable = false, length = 100)
    private String summaryVersion;

    @Column(nullable = false)
    private String summary;

    private DocumentSummary(Long documentVersionId, String summaryVersion, String summary) {
        this.documentVersionId = documentVersionId;
        this.summaryVersion = summaryVersion;
        this.summary = summary;
    }

    /** 문서 버전의 요약을 만든다. */
    public static DocumentSummary of(Long documentVersionId, String summaryVersion, String summary) {
        return new DocumentSummary(documentVersionId, summaryVersion, summary);
    }
}
