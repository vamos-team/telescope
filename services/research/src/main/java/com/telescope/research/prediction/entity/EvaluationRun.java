package com.telescope.research.prediction.entity;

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
 * 예측 평가 실행 한 번(#289). 질문 생성 실행 하나를 평가 기간의 리포트·실적과 견준다. 시작할 때 평가 분기·기간·기준 시점·판을
 * 고정해 두고, 작업이 끝나면 결과를 한 번만 채운다. 실행 상태·시각은 {@code jobId}의 {@code Job}에서 읽는다. 스키마는 V32.
 */
@Getter
@Entity
@Table(name = "evaluation_run")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class EvaluationRun extends BaseTimeEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false)
    private Long analysisRunId;

    /** 평가한 질문 생성 실행. */
    @Column(nullable = false)
    private Long predictionRunId;

    /** 평가 분기 {@code YYYYQn}. */
    @Column(nullable = false, length = 6)
    private String quarter;

    /** 리포트 기간의 시작(평가 분기가 끝난 다음 날). */
    @Column(nullable = false)
    private LocalDate windowFrom;

    /** 리포트 기간의 끝. */
    @Column(nullable = false)
    private LocalDate windowTo;

    /** 평가 기준 시점 = min(기간 끝, 시작한 날). 질문 생성의 기준 시점과 다르다. */
    @Column(nullable = false)
    private LocalDate asOfDate;

    /** 시작할 때의 활성 재무 데이터 판. 없으면 {@code null}(가정 대조가 빈다). */
    private Long dataVersionId;

    @Column(nullable = false)
    private Long jobId;

    @Column(nullable = false)
    private Long requestedBy;

    /** 근거 확인을 거친 ai 결과 JSON. 작업이 끝나기 전에는 비어 있다. */
    @JdbcTypeCode(SqlTypes.JSON)
    private String result;

    /** 근거 확인으로 뺀 리포트·쟁점·판정·가정 대조 수. 작업이 끝나기 전에는 비어 있다. */
    private Integer droppedCiteCount;

    private EvaluationRun(Long analysisRunId, Long predictionRunId, EvaluationWindow window, Long dataVersionId,
                          Long jobId, Long requestedBy) {
        this.analysisRunId = analysisRunId;
        this.predictionRunId = predictionRunId;
        this.quarter = window.quarter();
        this.windowFrom = window.from();
        this.windowTo = window.to();
        this.asOfDate = window.asOfDate();
        this.dataVersionId = dataVersionId;
        this.jobId = jobId;
        this.requestedBy = requestedBy;
    }

    /** 시작할 때의 입력으로 실행을 만든다. 결과는 비어 있다. */
    public static EvaluationRun start(Long analysisRunId, Long predictionRunId, EvaluationWindow window,
                                      Long dataVersionId, Long jobId, Long requestedBy) {
        return new EvaluationRun(Objects.requireNonNull(analysisRunId), Objects.requireNonNull(predictionRunId),
                Objects.requireNonNull(window), dataVersionId, Objects.requireNonNull(jobId),
                Objects.requireNonNull(requestedBy));
    }

    /** 고정한 평가 기간. */
    public EvaluationWindow window() {
        return new EvaluationWindow(quarter, windowFrom, windowTo, asOfDate);
    }

    /**
     * 결과를 채운다. 한 번만 할 수 있다.
     *
     * @throws IllegalStateException 이미 결과가 있을 때
     */
    public void complete(String resultJson, int droppedCiteCount) {
        if (this.result != null) {
            throw new IllegalStateException("평가 결과가 이미 있습니다: evaluationRunId=" + id);
        }
        this.result = Objects.requireNonNull(resultJson);
        this.droppedCiteCount = droppedCiteCount;
    }
}
