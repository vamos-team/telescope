package com.telescope.research.aisetting.entity;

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
 * 관리자 AI 설정의 한 버전(#986, D3). 바꿀 때마다 새 행을 쌓고 가장 최근 행이 지금 설정이다. 만든 뒤 바꾸지 않는다.
 * 작업 요청은 이 {@code id}(설정 버전)를 싣고, ai는 그 버전으로 키를 받는다.
 */
@Getter
@Entity
@Table(name = "ai_setting")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class AiSetting extends BaseTimeEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    /** {@code false}면 관리자 설정을 끈 버전이다(ai는 env로 돈다). */
    @Column(nullable = false, updatable = false)
    private boolean enabled;

    @Column(updatable = false, length = 20)
    private String provider;

    @Column(updatable = false, length = 100)
    private String defaultModel;

    /** 기능별 모델 JSON(예 {@code {"report":"claude-opus-5-5"}}). 변환은 서비스가 한다. */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false, updatable = false)
    private String models;

    @Column(updatable = false)
    private Long apiKeyId;

    @Column(updatable = false)
    private Long createdBy;

    /** 켠 설정 버전을 만든다. 값 검증은 서비스가 먼저 한다. */
    public static AiSetting enabled(String provider, String defaultModel, String modelsJson, Long apiKeyId, Long by) {
        AiSetting s = new AiSetting();
        s.enabled = true;
        s.provider = provider;
        s.defaultModel = defaultModel;
        s.models = modelsJson;
        s.apiKeyId = apiKeyId;
        s.createdBy = by;
        return s;
    }

    /** 끈 설정 버전을 만든다. */
    public static AiSetting disabled(Long by) {
        AiSetting s = new AiSetting();
        s.enabled = false;
        s.models = "{}";
        s.createdBy = by;
        return s;
    }
}
