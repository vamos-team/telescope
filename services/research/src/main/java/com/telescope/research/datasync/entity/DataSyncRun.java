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
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import java.time.LocalDateTime;
import java.util.Objects;

/**
 * 재무 데이터 적재 실행 한 번(작업 일지). 실행 상태·시각은 {@code jobId}의 {@code Job}에서 읽는다(V14).
 * 문서 적재 경고는 성공 결과를 저장할 때 한 번만 채운다.
 */
@Getter
@Entity
@Table(name = "data_sync_run")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class DataSyncRun extends BaseTimeEntity {

    /** 기존 이력·API와의 호환을 위해 통합 배치도 같은 원천 이름을 쓴다. */
    public static final String SOURCE_DART_XBRL = "dart_xbrl";

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false, length = 100)
    private String source;

    @Column(nullable = false)
    private Long jobId;

    /** 직접 실행한 관리자. 스케줄러가 시작했으면 비어 있다. */
    private Long requestedBy;

    /** 공용 문서 단계 경고 JSON. 실행 전·기존 이력은 null이고, 성공 결과와 함께 한 번 저장한다(#281). */
    @JdbcTypeCode(SqlTypes.JSON)
    private String warnings;

    /**
     * 이 실행이 받은 공용 문서 목록 JSON(준비·실패 모두, 원본·문서 JSON 위치 포함, #288). 추적용 기록이라 관리자 API에는 싣지 않는다.
     * 실행 전·기존 이력은 null이고, 성공 결과와 함께 한 번 저장한다.
     */
    @JdbcTypeCode(SqlTypes.JSON)
    private String documents;

    /** 적재 결과에서 알림에 쓰는 숫자만 모은 요약 JSON. 결과를 저장할 때 한 번 채우고, 요약을 만들지 못했거나 기존 이력은 null이다. */
    @JdbcTypeCode(SqlTypes.JSON)
    private String report;

    /**
     * 실행을 만들 때 활성이던 판(#487). 워커는 이 판의 단계별 지문과 비교해 바뀐 단계만 다시 만든다. 활성 판이 없었으면 비어 있다.
     * 시작 요청을 다시 보낼 때도 이 판을 보내고, "변경 없음" 결과가 이 판과 같다는 뜻인지 확인한다.
     */
    private Long baseDataVersionId;

    /** 관리자가 건너뛰기 없이 전체를 다시 만들라고 했는지(#487). 스케줄러 실행은 {@code false}. */
    @Column(nullable = false)
    private boolean forceRebuild;

    /** 끝난 결과를 슬랙으로 알린 시각. 아직 알리지 않았으면 비어 있다. */
    private LocalDateTime notifiedAt;

    private DataSyncRun(String source, Long jobId, Long requestedBy, Long baseDataVersionId, boolean forceRebuild) {
        this.source = source;
        this.jobId = jobId;
        this.requestedBy = requestedBy;
        this.baseDataVersionId = baseDataVersionId;
        this.forceRebuild = forceRebuild;
    }

    /** 정기공시 XBRL 적재 실행을 만든다. 비교 기준 판 없이, 건너뛰기를 허용한다. */
    public static DataSyncRun dartXbrl(Long jobId, Long requestedBy) {
        return dartXbrl(jobId, requestedBy, null, false);
    }

    /**
     * 정기공시 XBRL 적재 실행을 만든다(#487).
     *
     * @param baseDataVersionId 실행을 만들 때 활성이던 판. 없으면 {@code null}
     * @param forceRebuild      건너뛰기 없이 전체를 다시 만들지
     */
    public static DataSyncRun dartXbrl(Long jobId, Long requestedBy, Long baseDataVersionId, boolean forceRebuild) {
        return new DataSyncRun(SOURCE_DART_XBRL, jobId, requestedBy, baseDataVersionId, forceRebuild);
    }

    /** 받은 공용 문서 목록을 남긴다. 한 번만 저장한다. */
    public void recordDocuments(String documentsJson) {
        if (documents != null) {
            throw new IllegalStateException("적재 실행 문서 목록이 이미 저장됐습니다: runId=" + id);
        }
        documents = Objects.requireNonNull(documentsJson);
    }

    public void recordReport(String reportJson) {
        if (report == null) {
            report = reportJson;
        }
    }

    public void recordWarnings(String warningsJson) {
        if (warnings != null) {
            throw new IllegalStateException("적재 실행 경고가 이미 저장됐습니다: runId=" + id);
        }
        warnings = Objects.requireNonNull(warningsJson);
    }
}
