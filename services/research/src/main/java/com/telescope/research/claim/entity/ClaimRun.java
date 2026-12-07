package com.telescope.research.claim.entity;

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
 * 주장 만들기 실행 한 번(#498). 실행할 때의 캔버스 상태·기준 시점·허용 문서·고른 카드·사용자 입력을 고정해 남기고,
 * 작업이 끝나면 근거를 다시 확인한 결과를 한 번 저장한다. 결과는 고치지 않는다(다시 만들면 새 실행).
 */
@Getter
@Entity
@Table(name = "claim_run")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class ClaimRun extends BaseTimeEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false)
    private Long canvasId;

    @Column(nullable = false)
    private Long canvasLastSeq;

    /** 실행할 때의 캔버스 상태 JSON({@code quarter}, {@code cards}, {@code links}). 근거 재확인 범위를 여기서 계산한다. */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private String canvasSnapshot;

    @Column(nullable = false)
    private LocalDate asOfDate;

    /** 실행에 쓴 재무 데이터 판. 판이 없었으면 비어 있다. */
    private Long dataVersionId;

    /** 이 실행에 허용한 문서 버전 번호 목록 JSON. */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private String allowedDocumentVersionIds;

    @Column(nullable = false)
    private Long jobId;

    @Column(nullable = false)
    private Long requestedBy;

    /** 세우고 싶은 주장의 방향(앞뒤 공백을 지운 값). */
    @Column(nullable = false)
    private String userPrompt;

    /** 사용자가 고른 카드 ID 목록 JSON. */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private String selectedCardIds;

    /** 근거를 다시 확인한 결과 JSON. 작업이 끝나기 전에는 비어 있다. */
    @JdbcTypeCode(SqlTypes.JSON)
    private String result;

    /** 범위·기준 시점 밖이라 뺀 근거 수. 결과를 저장할 때 채운다. */
    private Integer droppedCiteCount;

    private ClaimRun(Long canvasId, Long canvasLastSeq, String canvasSnapshot, LocalDate asOfDate, Long dataVersionId,
                     String allowedDocumentVersionIds, Long jobId, Long requestedBy, String userPrompt,
                     String selectedCardIds) {
        this.canvasId = canvasId;
        this.canvasLastSeq = canvasLastSeq;
        this.canvasSnapshot = canvasSnapshot;
        this.asOfDate = asOfDate;
        this.dataVersionId = dataVersionId;
        this.allowedDocumentVersionIds = allowedDocumentVersionIds;
        this.jobId = jobId;
        this.requestedBy = requestedBy;
        this.userPrompt = userPrompt;
        this.selectedCardIds = selectedCardIds;
    }

    /** 실행을 시작한다. 입력은 모두 시작할 때 고정한 값이다. */
    public static ClaimRun start(Long canvasId, Long canvasLastSeq, String canvasSnapshot, LocalDate asOfDate,
                                 Long dataVersionId, String allowedDocumentVersionIds, Long jobId, Long requestedBy,
                                 String userPrompt, String selectedCardIds) {
        return new ClaimRun(Objects.requireNonNull(canvasId), Objects.requireNonNull(canvasLastSeq),
                Objects.requireNonNull(canvasSnapshot), Objects.requireNonNull(asOfDate), dataVersionId,
                Objects.requireNonNull(allowedDocumentVersionIds), Objects.requireNonNull(jobId),
                Objects.requireNonNull(requestedBy), Objects.requireNonNull(userPrompt),
                Objects.requireNonNull(selectedCardIds));
    }

    /**
     * 근거를 다시 확인한 결과를 한 번 저장한다.
     *
     * @throws IllegalStateException 이미 결과가 있을 때
     */
    public void complete(String resultJson, int droppedCiteCount) {
        if (this.result != null) {
            throw new IllegalStateException("주장 결과가 이미 있습니다: claimRunId=" + id);
        }
        this.result = Objects.requireNonNull(resultJson);
        this.droppedCiteCount = droppedCiteCount;
    }
}
