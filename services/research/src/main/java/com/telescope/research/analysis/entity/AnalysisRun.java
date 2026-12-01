package com.telescope.research.analysis.entity;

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
 * 분석(검토) 실행 한 번. 시작할 때의 입력(기준 시점, 캔버스 상태, 허용 문서)을 고정해 두고,
 * 작업이 끝나면 결과를 한 번만 채운다. 다시 분석하면 새 실행이다(결과는 고치지 않고 쌓는다).
 * 실행 상태·시각은 {@code jobId}의 {@code Job}에서 읽는다. 스키마는 V6, V20.
 */
@Getter
@Entity
@Table(name = "analysis_run")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class AnalysisRun extends BaseTimeEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false)
    private Long canvasId;

    /** 분석한 캔버스 상태의 마지막 편집 번호. */
    @Column(nullable = false)
    private Long canvasLastSeq;

    /** 분석한 캔버스 상태(카드·연결 JSON). 결과의 근거 확인(C10)에 쓴다. */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private String canvasSnapshot;

    /** 캔버스 일부를 복원하지 못한 이유(문자열 배열 JSON). 비어 있으면 {@code []}. */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private String canvasWarnings;

    /** 기준 시점. 캔버스 분기의 마지막 날(C2). */
    @Column(nullable = false)
    private LocalDate asOfDate;

    /** 활성 재무 데이터 판. 없었으면 비어 있다(C4). */
    private Long dataVersionId;

    @Column(nullable = false)
    private Long jobId;

    @Column(nullable = false)
    private Long requestedBy;

    /** 이번 실행에만 쓰는 검토 기준(C3). */
    private String userInput;

    /** ai 결과 JSON(근거 확인을 거친 것). 작업이 끝나기 전에는 비어 있다. */
    @JdbcTypeCode(SqlTypes.JSON)
    private String result;

    /** 근거 확인으로 뺀 근거 수. 작업이 끝나기 전에는 비어 있다. */
    private Integer droppedCiteCount;

    private AnalysisRun(Long canvasId, Long canvasLastSeq, String canvasSnapshot, String canvasWarnings,
                        LocalDate asOfDate, Long dataVersionId, Long jobId, Long requestedBy, String userInput) {
        this.canvasId = canvasId;
        this.canvasLastSeq = canvasLastSeq;
        this.canvasSnapshot = canvasSnapshot;
        this.canvasWarnings = canvasWarnings;
        this.asOfDate = asOfDate;
        this.dataVersionId = dataVersionId;
        this.jobId = jobId;
        this.requestedBy = requestedBy;
        this.userInput = userInput;
    }

    /** 시작할 때의 입력으로 실행을 만든다. 결과는 비어 있다. */
    public static AnalysisRun start(Long canvasId, Long canvasLastSeq, String canvasSnapshot, String canvasWarnings,
                                    LocalDate asOfDate, Long dataVersionId, Long jobId, Long requestedBy,
                                    String userInput) {
        return new AnalysisRun(Objects.requireNonNull(canvasId), Objects.requireNonNull(canvasLastSeq),
                Objects.requireNonNull(canvasSnapshot), Objects.requireNonNull(canvasWarnings),
                Objects.requireNonNull(asOfDate), dataVersionId, Objects.requireNonNull(jobId),
                Objects.requireNonNull(requestedBy), userInput);
    }

    /**
     * 결과를 채운다. 한 번만 할 수 있다.
     *
     * @throws IllegalStateException 이미 결과가 있을 때
     */
    public void complete(String resultJson, int droppedCiteCount) {
        if (this.result != null) {
            throw new IllegalStateException("분석 결과가 이미 있습니다: analysisRunId=" + id);
        }
        this.result = Objects.requireNonNull(resultJson);
        this.droppedCiteCount = droppedCiteCount;
    }
}
