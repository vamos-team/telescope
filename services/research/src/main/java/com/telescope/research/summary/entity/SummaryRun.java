package com.telescope.research.summary.entity;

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
 * 정리 실행 한 번(#630, docs/ai/agent-summary.md 7·8장). 실행할 때의 캔버스 상태·기준 시점·허용 문서·고른 카드·지시를
 * 고정해 남기고, cite를 다시 확인한 결과를 한 번 저장한다. 고치지 않고 실행마다 쌓는다(다시 생성도 새 실행).
 */
@Getter
@Entity
@Table(name = "summary_run")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class SummaryRun extends BaseTimeEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false)
    private Long canvasId;

    @Column(nullable = false)
    private Long canvasLastSeq;

    /** 실행할 때의 캔버스 상태 JSON({@code quarter}, {@code cards}, {@code links}). */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private String canvasSnapshot;

    @Column(nullable = false)
    private LocalDate asOfDate;

    /** 실행에 쓴 재무 데이터 판. 판이 없었으면 비어 있다. */
    private Long dataVersionId;

    /** 이 실행에 허용한 문서 JSON({@code documentId}, {@code documentVersionId}, {@code publishedDate} 목록). */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private String allowedDocuments;

    /** 사용자가 고른 근거 카드 ID JSON 목록(고른 순서). */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private String selectedCardIds;

    @Column(nullable = false)
    private Long jobId;

    @Column(nullable = false)
    private Long requestedBy;

    /** 실행을 시작한 요청을 보낸 곳({@code web}·{@code stela}). 표시용이다. */
    @Column(nullable = false)
    private String createdSource;

    /** 정리 지시(앞뒤 공백을 지운 값). */
    @Column(nullable = false)
    private String instruction;

    /** cite를 다시 확인한 결과 JSON({@code schemaVersion}, {@code summary}, {@code meta}). 작업이 끝나기 전에는 비어 있다. */
    @JdbcTypeCode(SqlTypes.JSON)
    private String result;

    /** 재확인에서 뺀 cite 수. 결과를 저장할 때 채운다. */
    private Integer droppedCiteCount;

    /** 재확인에서 뺀 차트 수. 결과를 저장할 때 채운다. */
    private Integer droppedChartCount;

    private SummaryRun(Long canvasId, Long canvasLastSeq, String canvasSnapshot, LocalDate asOfDate, Long dataVersionId,
                       String allowedDocuments, String selectedCardIds, Long jobId, Long requestedBy,
                       String createdSource, String instruction) {
        this.canvasId = canvasId;
        this.canvasLastSeq = canvasLastSeq;
        this.canvasSnapshot = canvasSnapshot;
        this.asOfDate = asOfDate;
        this.dataVersionId = dataVersionId;
        this.allowedDocuments = allowedDocuments;
        this.selectedCardIds = selectedCardIds;
        this.jobId = jobId;
        this.requestedBy = requestedBy;
        this.createdSource = createdSource;
        this.instruction = instruction;
    }

    /** 실행을 시작한다. 입력은 모두 시작할 때 고정한 값이다. */
    public static SummaryRun start(Long canvasId, Long canvasLastSeq, String canvasSnapshot, LocalDate asOfDate,
                                   Long dataVersionId, String allowedDocuments, String selectedCardIds, Long jobId,
                                   Long requestedBy, String createdSource, String instruction) {
        return new SummaryRun(Objects.requireNonNull(canvasId), Objects.requireNonNull(canvasLastSeq),
                Objects.requireNonNull(canvasSnapshot), Objects.requireNonNull(asOfDate), dataVersionId,
                Objects.requireNonNull(allowedDocuments), Objects.requireNonNull(selectedCardIds),
                Objects.requireNonNull(jobId), Objects.requireNonNull(requestedBy),
                Objects.requireNonNull(createdSource), Objects.requireNonNull(instruction));
    }

    /**
     * cite를 다시 확인한 결과를 한 번 저장한다.
     *
     * @throws IllegalStateException 이미 결과가 있을 때
     */
    public void complete(String resultJson, int droppedCiteCount, int droppedChartCount) {
        if (this.result != null) {
            throw new IllegalStateException("정리 결과가 이미 있습니다: summaryRunId=" + id);
        }
        this.result = Objects.requireNonNull(resultJson);
        this.droppedCiteCount = droppedCiteCount;
        this.droppedChartCount = droppedChartCount;
    }
}
