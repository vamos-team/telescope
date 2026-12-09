package com.telescope.research.analystview.entity;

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
 * 애널리스트 Agent 실행 한 번(#657, docs/backend/analyst-view.md). 실행할 때의 캔버스 상태·기준 시점·판·허용 문서·고른 카드·
 * 대상 회사를 고정해 남기고, 다시 확인한 결과를 한 번 저장한다. 고치지 않고 실행마다 쌓는다(다시 생성도 새 실행).
 */
@Getter
@Entity
@Table(name = "analyst_view_run")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class AnalystViewRun extends BaseTimeEntity {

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

    /** 실행에 쓴 재무 데이터 판. 판이 없으면 실행을 만들지 않는다. */
    @Column(nullable = false)
    private Long dataVersionId;

    /** 이 실행에 허용한 문서 JSON({@code documentId}, {@code documentVersionId}, {@code publishedDate} 목록). */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private String allowedDocuments;

    /** 사용자가 고른 카드 ID JSON 목록(고른 순서). */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private String selectedCardIds;

    /** 대상 회사({@code SKT}·{@code KT}·{@code LGU+}). */
    @Column(nullable = false)
    private String company;

    @Column(nullable = false)
    private Long jobId;

    @Column(nullable = false)
    private Long requestedBy;

    /** 실행을 시작한 요청을 보낸 곳({@code web}·{@code stela}). 표시용이다. */
    @Column(nullable = false)
    private String createdSource;

    /** 다시 확인한 결과 JSON. 작업이 끝나기 전에는 비어 있다. */
    @JdbcTypeCode(SqlTypes.JSON)
    private String result;

    /** 재확인에서 뺀 cite 수. 결과를 저장할 때 채운다. */
    private Integer droppedCiteCount;

    /** 둘러보기 연간 결과를 옮겨 만든 실행이면 그 연간 실행(#679). 캔버스에서 실행한 것은 비어 있다. */
    private Long sourceInsightId;

    private AnalystViewRun(Long canvasId, Long canvasLastSeq, String canvasSnapshot, LocalDate asOfDate,
                           Long dataVersionId, String allowedDocuments, String selectedCardIds, String company,
                           Long jobId, Long requestedBy, String createdSource) {
        this.canvasId = canvasId;
        this.canvasLastSeq = canvasLastSeq;
        this.canvasSnapshot = canvasSnapshot;
        this.asOfDate = asOfDate;
        this.dataVersionId = dataVersionId;
        this.allowedDocuments = allowedDocuments;
        this.selectedCardIds = selectedCardIds;
        this.company = company;
        this.jobId = jobId;
        this.requestedBy = requestedBy;
        this.createdSource = createdSource;
    }

    /** 실행을 시작한다. 입력은 모두 시작할 때 고정한 값이다. */
    public static AnalystViewRun start(Long canvasId, Long canvasLastSeq, String canvasSnapshot, LocalDate asOfDate,
                                       Long dataVersionId, String allowedDocuments, String selectedCardIds,
                                       String company, Long jobId, Long requestedBy, String createdSource) {
        return new AnalystViewRun(Objects.requireNonNull(canvasId), Objects.requireNonNull(canvasLastSeq),
                Objects.requireNonNull(canvasSnapshot), Objects.requireNonNull(asOfDate),
                Objects.requireNonNull(dataVersionId), Objects.requireNonNull(allowedDocuments),
                Objects.requireNonNull(selectedCardIds), Objects.requireNonNull(company), Objects.requireNonNull(jobId),
                Objects.requireNonNull(requestedBy), Objects.requireNonNull(createdSource));
    }

    /**
     * 둘러보기 연간 결과를 옮겨 만든 실행이라고 남긴다(#679). 결과를 저장하기 전에 한 번만 부른다.
     *
     * @throws IllegalStateException 이미 결과가 있을 때
     */
    public void markCopiedFrom(Long insightRunId) {
        if (this.result != null) {
            throw new IllegalStateException("결과가 있는 실행의 출처는 바꿀 수 없습니다: analystViewRunId=" + id);
        }
        this.sourceInsightId = Objects.requireNonNull(insightRunId);
    }

    /**
     * 다시 확인한 결과를 한 번 저장한다.
     *
     * @throws IllegalStateException 이미 결과가 있을 때
     */
    public void complete(String resultJson, int droppedCiteCount) {
        if (this.result != null) {
            throw new IllegalStateException("애널리스트 Agent 결과가 이미 있습니다: analystViewRunId=" + id);
        }
        this.result = Objects.requireNonNull(resultJson);
        this.droppedCiteCount = droppedCiteCount;
    }
}
