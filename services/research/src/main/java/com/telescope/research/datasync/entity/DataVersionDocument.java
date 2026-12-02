package com.telescope.research.datasync.entity;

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

/**
 * 판에 들어간 공용 문서 버전 하나(#288, #325). 같은 적재 배치의 DuckDB 원문 표·ChromaDB 조각과 짝이라, 분석은 고른 판의
 * 목록에서만 공용 문서를 허용한다. 스키마는 V23.
 *
 * <p>{@code validTo}는 정정공시가 나오면 생기는 값이라 내용 버전(불변)이 아니라 판마다 둔다. 만든 뒤 바꾸지 않는다.
 * {@code documentVersionId}는 다른 도메인(document)의 ID라 연관관계 대신 숫자로 둔다.
 */
@Getter
@Entity
@Table(name = "data_version_document")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class DataVersionDocument extends BaseTimeEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false)
    private Long dataVersionId;

    @Column(nullable = false)
    private Long documentVersionId;

    /** 이 판에서 문서가 더는 유효하지 않은 날(정정공시 접수일). 비어 있으면 종료일 없음. */
    private LocalDate validTo;

    private DataVersionDocument(Long dataVersionId, Long documentVersionId, LocalDate validTo) {
        this.dataVersionId = dataVersionId;
        this.documentVersionId = documentVersionId;
        this.validTo = validTo;
    }

    /** 판에 공용 문서 버전 하나를 넣는다. */
    public static DataVersionDocument of(Long dataVersionId, Long documentVersionId, LocalDate validTo) {
        return new DataVersionDocument(dataVersionId, documentVersionId, validTo);
    }
}
