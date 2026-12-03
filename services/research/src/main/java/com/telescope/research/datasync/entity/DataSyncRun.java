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

    private DataSyncRun(String source, Long jobId, Long requestedBy) {
        this.source = source;
        this.jobId = jobId;
        this.requestedBy = requestedBy;
    }

    /** 정기공시 XBRL 적재 실행을 만든다. */
    public static DataSyncRun dartXbrl(Long jobId, Long requestedBy) {
        return new DataSyncRun(SOURCE_DART_XBRL, jobId, requestedBy);
    }

    /** 받은 공용 문서 목록을 남긴다. 한 번만 저장한다. */
    public void recordDocuments(String documentsJson) {
        if (documents != null) {
            throw new IllegalStateException("적재 실행 문서 목록이 이미 저장됐습니다: runId=" + id);
        }
        documents = Objects.requireNonNull(documentsJson);
    }

    public void recordWarnings(String warningsJson) {
        if (warnings != null) {
            throw new IllegalStateException("적재 실행 경고가 이미 저장됐습니다: runId=" + id);
        }
        warnings = Objects.requireNonNull(warningsJson);
    }
}
