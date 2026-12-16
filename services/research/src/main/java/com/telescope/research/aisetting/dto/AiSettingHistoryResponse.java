package com.telescope.research.aisetting.dto;

import java.time.LocalDateTime;
import java.util.Map;

/**
 * 설정 버전 하나(#986, 이력 화면). 키는 뒤 4자리만.
 *
 * @param version      설정 버전
 * @param enabled      {@code false}면 관리자 설정을 끈 버전
 * @param provider     제공자
 * @param defaultModel 기본 모델
 * @param models       기능별 모델
 * @param keyLast4     키 뒤 4자리
 * @param createdBy    바꾼 관리자
 * @param createdAt    바꾼 시각
 */
public record AiSettingHistoryResponse(Long version, boolean enabled, String provider, String defaultModel,
                                       Map<String, String> models, String keyLast4, Long createdBy, LocalDateTime createdAt) {
}
