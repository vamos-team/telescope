package com.telescope.research.aisetting.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/**
 * 저장 전 연결 확인 요청(#986, D8). ai가 짧은 호출을 해 보고 결과만 돌려준다.
 *
 * @param provider {@code openai} · {@code anthropic}
 * @param model    시험할 모델
 * @param apiKey   시험할 키. 비우면 지금 저장된 키(같은 제공자일 때)로 시험한다
 */
public record AiSettingTestRequest(
        @NotBlank String provider,
        @NotBlank @Pattern(regexp = AiSettingUpdateRequest.MODEL_PATTERN) String model,
        @Size(max = 500) String apiKey
) {
    @Override
    public String toString() {
        return "AiSettingTestRequest[provider=" + provider + ", model=" + model
                + ", apiKey=" + (apiKey == null ? "null" : "***") + "]";
    }
}
