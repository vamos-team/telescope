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

/**
 * 쓸 수 있는 재무 데이터 판 하나. 적재가 성공했을 때만 생긴다. 판마다 DuckDB 파일이 따로 있다({@code filePath}).
 *
 * <p>활성 판은 언제나 하나다(DB 부분 유일 색인). 새 판을 켤 때 이전 판을 먼저 끈다. 판 파일 위치는 바뀌지 않는다.
 * 같은 배치가 적재한 공용 문서 목록은 {@link DataVersionDocument}에 있다(#288).
 */
@Getter
@Entity
@Table(name = "data_version")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class DataVersion extends BaseTimeEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false)
    private Long dataSyncRunId;

    @Column(name = "is_active", nullable = false)
    private boolean active;

    @Column(nullable = false, length = 500)
    private String filePath;

    /**
     * 이 판의 공용 문서 조각을 만든 임베딩 모델 {@code 모델@커밋}(#288). agent는 이 모델로 검색어 벡터를 만들고 retrieval은
     * 다르면 거절한다. 문서 적재가 없던 판은 비어 있다.
     */
    @Column(length = 255)
    private String embed;

    /**
     * 이 판을 만든 단계별 입력 지문 {@code { 단계 이름: 지문 }}(#487). 다음 적재가 이 값과 비교해 바뀐 단계만 다시 만든다.
     * 지문을 돌려주지 않은 적재(건너뛰기 전)로 만든 판은 비어 있고, 그때 워커는 전체를 다시 만든다.
     */
    @JdbcTypeCode(SqlTypes.JSON)
    private String stageFingerprints;

    private DataVersion(Long dataSyncRunId, String filePath, String embed, String stageFingerprints) {
        this.dataSyncRunId = dataSyncRunId;
        this.filePath = filePath;
        this.embed = embed;
        this.stageFingerprints = stageFingerprints;
        this.active = true;
    }

    /** 실행이 만든 파일로 새 활성 판을 만든다. 이전 활성 판은 부르는 쪽이 먼저 끈다. 문서 적재가 없던 판이면 {@code embed}가 비어 있다. */
    public static DataVersion activeOf(Long dataSyncRunId, String filePath, String embed) {
        return activeOf(dataSyncRunId, filePath, embed, null);
    }

    /**
     * 단계별 입력 지문과 함께 새 활성 판을 만든다(#487).
     *
     * @param stageFingerprints 단계별 입력 지문 JSON. 워커가 돌려주지 않았으면 {@code null}
     */
    public static DataVersion activeOf(Long dataSyncRunId, String filePath, String embed, String stageFingerprints) {
        return new DataVersion(dataSyncRunId, filePath, embed, stageFingerprints);
    }

    /** 이 판을 끈다(새 판이 켜질 때). */
    public void deactivate() {
        this.active = false;
    }
}
