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

import java.time.LocalDate;
import java.util.Objects;

/**
 * 보고서 생성 한 번(#830, docs/ai/agent-report.md). 생성할 때의 캔버스 상태·기준 시점·판·허용 문서·묶음 키를 고정해 남긴다.
 * 묶음마다의 실행과 결과는 {@link ReportRun}이 가진다. 고치지 않고 생성마다 쌓는다(다시 생성도 새 보고서).
 */
@Getter
@Entity
@Table(name = "report")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class Report extends BaseTimeEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false)
    private Long canvasId;

    @Column(nullable = false)
    private Long canvasLastSeq;

    /** 생성할 때의 캔버스 상태 JSON({@code quarter}, {@code cards}, {@code links}). */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private String canvasSnapshot;

    @Column(nullable = false)
    private LocalDate asOfDate;

    /** 생성에 쓴 재무 데이터 판. 판이 없으면 비어 있다(참고 의견만 못 받는다). */
    private Long dataVersionId;

    /** 이 생성에 허용한 문서 JSON({@code documentId}, {@code documentVersionId}, {@code publishedDate} 목록). */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private String allowedDocuments;

    /** 묶음 키를 정렬한 JSON 목록. 같은 묶음 집합으로 진행 중인 보고서를 찾는 데 쓴다. */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private String bundleKeys;

    @Column(nullable = false)
    private Long requestedBy;

    /** 생성을 시작한 요청을 보낸 곳({@code web}·{@code stela}). 표시용이다. */
    @Column(nullable = false)
    private String createdSource;

    private Report(Long canvasId, Long canvasLastSeq, String canvasSnapshot, LocalDate asOfDate, Long dataVersionId,
                   String allowedDocuments, String bundleKeys, Long requestedBy, String createdSource) {
        this.canvasId = canvasId;
        this.canvasLastSeq = canvasLastSeq;
        this.canvasSnapshot = canvasSnapshot;
        this.asOfDate = asOfDate;
        this.dataVersionId = dataVersionId;
        this.allowedDocuments = allowedDocuments;
        this.bundleKeys = bundleKeys;
        this.requestedBy = requestedBy;
        this.createdSource = createdSource;
    }

    /** 보고서 생성을 시작한다. 입력은 모두 시작할 때 고정한 값이다. 판({@code dataVersionId})만 비어 있을 수 있다. */
    public static Report start(Long canvasId, Long canvasLastSeq, String canvasSnapshot, LocalDate asOfDate,
                               Long dataVersionId, String allowedDocuments, String bundleKeys, Long requestedBy,
                               String createdSource) {
        return new Report(Objects.requireNonNull(canvasId), Objects.requireNonNull(canvasLastSeq),
                Objects.requireNonNull(canvasSnapshot), Objects.requireNonNull(asOfDate), dataVersionId,
                Objects.requireNonNull(allowedDocuments), Objects.requireNonNull(bundleKeys),
                Objects.requireNonNull(requestedBy), Objects.requireNonNull(createdSource));
    }
}
