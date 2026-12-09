package com.telescope.research.analystinsight.entity;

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
 * 둘러보기 연간 애널리스트 Agent 실행 한 번(#669, analyst-view.md 4장). 회사·연도·기준 시점·판·허용 문서를 고정해 남기고,
 * 다시 확인한 결과를 한 번 저장한다. 고치지 않고 실행마다 쌓는다.
 */
@Getter
@Entity
@Table(name = "analyst_insight_run")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class AnalystInsightRun extends BaseTimeEntity {

    /** 적재 뒤 배치가 만든 실행. */
    public static final String SOURCE_BATCH = "batch";
    /** 관리자가 만든 실행. */
    public static final String SOURCE_ADMIN = "admin";

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false)
    private String company;

    @Column(nullable = false)
    private Integer year;

    @Column(nullable = false)
    private LocalDate asOfDate;

    @Column(nullable = false)
    private Long dataVersionId;

    /** 이 실행에 허용한 문서 JSON({@code documentId}, {@code documentVersionId}, {@code publishedDate} 목록). */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private String allowedDocuments;

    @Column(nullable = false)
    private Long jobId;

    /** 만든 경로({@link #SOURCE_BATCH}·{@link #SOURCE_ADMIN}). */
    @Column(nullable = false)
    private String createdSource;

    /** 관리자 실행이면 그 관리자. 배치면 비어 있다. */
    private Long requestedBy;

    /** 다시 확인한 결과 JSON. 작업이 끝나기 전에는 비어 있다. */
    @JdbcTypeCode(SqlTypes.JSON)
    private String result;

    /** 재확인에서 뺀 cite 수. 결과를 저장할 때 채운다. */
    private Integer droppedCiteCount;

    private AnalystInsightRun(String company, int year, LocalDate asOfDate, Long dataVersionId, String allowedDocuments,
                              Long jobId, String createdSource, Long requestedBy) {
        this.company = company;
        this.year = year;
        this.asOfDate = asOfDate;
        this.dataVersionId = dataVersionId;
        this.allowedDocuments = allowedDocuments;
        this.jobId = jobId;
        this.createdSource = createdSource;
        this.requestedBy = requestedBy;
    }

    /** 실행을 시작한다. 입력은 모두 시작할 때 고정한 값이다. */
    public static AnalystInsightRun start(String company, int year, LocalDate asOfDate, Long dataVersionId,
                                          String allowedDocuments, Long jobId, String createdSource, Long requestedBy) {
        return new AnalystInsightRun(Objects.requireNonNull(company), year, Objects.requireNonNull(asOfDate),
                Objects.requireNonNull(dataVersionId), Objects.requireNonNull(allowedDocuments),
                Objects.requireNonNull(jobId), Objects.requireNonNull(createdSource), requestedBy);
    }

    /**
     * 다시 확인한 결과를 한 번 저장한다.
     *
     * @throws IllegalStateException 이미 결과가 있을 때
     */
    public void complete(String resultJson, int droppedCiteCount) {
        if (this.result != null) {
            throw new IllegalStateException("연간 애널리스트 Agent 결과가 이미 있습니다: analystInsightRunId=" + id);
        }
        this.result = Objects.requireNonNull(resultJson);
        this.droppedCiteCount = droppedCiteCount;
    }
}
