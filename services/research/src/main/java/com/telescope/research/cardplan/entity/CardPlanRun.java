package com.telescope.research.cardplan.entity;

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
 * 프롬프트 카드 구성 실행 한 번(#527, docs/backend/card-plan.md 6장). 실행할 때의 캔버스 상태·기준 시점·허용 문서·문장을
 * 고정해 남기고, 범위를 다시 확인한 배치안을 한 번 저장한다. 고치지 않고 실행마다 쌓는다.
 */
@Getter
@Entity
@Table(name = "card_plan_run")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class CardPlanRun extends BaseTimeEntity {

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

    /** 실행에 쓴 재무 데이터 판. 판이 없었으면 비어 있다(표·대시보드 카드를 남기지 않는다). */
    private Long dataVersionId;

    /** 이 실행에 허용한 문서 JSON({@code documentId}, {@code documentVersionId}, {@code publishedDate} 목록). */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private String allowedDocuments;

    @Column(nullable = false)
    private Long jobId;

    @Column(nullable = false)
    private Long requestedBy;

    /** 입력창에 쓴 문장(앞뒤 공백을 지운 값). */
    @Column(nullable = false)
    private String prompt;

    /** 범위를 다시 확인한 배치안 JSON({@code cards}, {@code links}, {@code warnings}). 작업이 끝나기 전에는 비어 있다. */
    @JdbcTypeCode(SqlTypes.JSON)
    private String result;

    /** 재확인에서 뺀 카드·연결과 지운 {@code memo}·{@code reason} 수. 결과를 저장할 때 채운다. */
    private Integer droppedCount;

    private CardPlanRun(Long canvasId, Long canvasLastSeq, String canvasSnapshot, LocalDate asOfDate, Long dataVersionId,
                        String allowedDocuments, Long jobId, Long requestedBy, String prompt) {
        this.canvasId = canvasId;
        this.canvasLastSeq = canvasLastSeq;
        this.canvasSnapshot = canvasSnapshot;
        this.asOfDate = asOfDate;
        this.dataVersionId = dataVersionId;
        this.allowedDocuments = allowedDocuments;
        this.jobId = jobId;
        this.requestedBy = requestedBy;
        this.prompt = prompt;
    }

    /** 실행을 시작한다. 입력은 모두 시작할 때 고정한 값이다. */
    public static CardPlanRun start(Long canvasId, Long canvasLastSeq, String canvasSnapshot, LocalDate asOfDate,
                                    Long dataVersionId, String allowedDocuments, Long jobId, Long requestedBy,
                                    String prompt) {
        return new CardPlanRun(Objects.requireNonNull(canvasId), Objects.requireNonNull(canvasLastSeq),
                Objects.requireNonNull(canvasSnapshot), Objects.requireNonNull(asOfDate), dataVersionId,
                Objects.requireNonNull(allowedDocuments), Objects.requireNonNull(jobId),
                Objects.requireNonNull(requestedBy), Objects.requireNonNull(prompt));
    }

    /**
     * 범위를 다시 확인한 배치안을 한 번 저장한다.
     *
     * @throws IllegalStateException 이미 결과가 있을 때
     */
    public void complete(String resultJson, int droppedCount) {
        if (this.result != null) {
            throw new IllegalStateException("카드 구성 결과가 이미 있습니다: cardPlanRunId=" + id);
        }
        this.result = Objects.requireNonNull(resultJson);
        this.droppedCount = droppedCount;
    }
}
