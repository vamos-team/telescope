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
 * 질문 생성 실행 한 번(분석 실행 하나에서 여러 번 만들 수 있다). 시작할 때 넘긴 주장 ID를 고정해 두고,
 * 작업이 끝나면 결과를 한 번만 채운다. 실행 상태·시각은 {@code jobId}의 {@code Job}에서 읽는다. 스키마는 V7, V21.
 */
@Getter
@Entity
@Table(name = "prediction_run")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class PredictionRun extends BaseTimeEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false)
    private Long analysisRunId;

    /** 기준 시점. 바탕 분석과 같다. */
    @Column(nullable = false)
    private LocalDate asOfDate;

    @Column(nullable = false)
    private Long jobId;

    @Column(nullable = false)
    private Long requestedBy;

    /** 넘긴 주장 ID 목록(문자열 배열 JSON). */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private String selectedClaimIds;

    /** ai 결과 JSON(근거 확인과 ID 부여를 거친 것). 작업이 끝나기 전에는 비어 있다. */
    @JdbcTypeCode(SqlTypes.JSON)
    private String result;

    /** 근거 확인으로 뺀 근거 수. 작업이 끝나기 전에는 비어 있다. */
    private Integer droppedCiteCount;

    private PredictionRun(Long analysisRunId, LocalDate asOfDate, Long jobId, Long requestedBy, String selectedClaimIds) {
        this.analysisRunId = analysisRunId;
        this.asOfDate = asOfDate;
        this.jobId = jobId;
        this.requestedBy = requestedBy;
        this.selectedClaimIds = selectedClaimIds;
    }

    /** 시작할 때의 입력으로 실행을 만든다. 결과는 비어 있다. */
    public static PredictionRun start(Long analysisRunId, LocalDate asOfDate, Long jobId, Long requestedBy,
                                      String selectedClaimIds) {
        return new PredictionRun(Objects.requireNonNull(analysisRunId), Objects.requireNonNull(asOfDate),
                Objects.requireNonNull(jobId), Objects.requireNonNull(requestedBy), Objects.requireNonNull(selectedClaimIds));
    }

    /**
     * 결과를 채운다. 한 번만 할 수 있다.
     *
     * @throws IllegalStateException 이미 결과가 있을 때
     */
    public void complete(String resultJson, int droppedCiteCount) {
        if (this.result != null) {
            throw new IllegalStateException("질문 생성 결과가 이미 있습니다: predictionRunId=" + id);
        }
        this.result = Objects.requireNonNull(resultJson);
        this.droppedCiteCount = droppedCiteCount;
    }
}
