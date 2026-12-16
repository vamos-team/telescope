package com.telescope.research.aisetting.dto;

import java.time.LocalDateTime;
import java.util.Map;

/**
 * 지금 관리자 AI 설정(#986). API 키 원문은 싣지 않는다.
 *
 * @param source                   {@code admin}(관리자 설정이 켜져 있음) · {@code env}(꺼져 있어 각 서버 env로 돈다)
 * @param version                  설정 버전. {@code env}면 {@code null}
 * @param provider                 제공자. {@code env}면 {@code null}
 * @param defaultModel             기본 모델
 * @param models                   기능별 모델(지정한 것만)
 * @param apiKey                   등록된 키 정보. {@code env}면 {@code null}
 * @param updatedBy                이 버전을 만든 관리자
 * @param updatedAt                이 버전을 만든 시각
 * @param keyRegistrationAvailable 키를 등록할 수 있는지(KMS 설정이 없으면 {@code false}, D4)
 */
public record AiSettingResponse(
        String source,
        Long version,
        String provider,
        String defaultModel,
        Map<String, String> models,
        KeyInfo apiKey,
        Long updatedBy,
        LocalDateTime updatedAt,
        boolean keyRegistrationAvailable
) {
    /**
     * 등록된 키의 표시 정보.
     *
     * @param last4        뒤 4자리
     * @param registeredBy 등록한 관리자
     * @param registeredAt 등록한 시각
     */
    public record KeyInfo(String last4, Long registeredBy, LocalDateTime registeredAt) {
    }
}
