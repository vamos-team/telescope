package com.telescope.research.aisetting.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

import java.util.Map;

/**
 * 관리자 AI 설정 저장 요청(#986, api-spec 6.2). 저장할 때마다 새 설정 버전이 쌓인다.
 *
 * @param provider     {@code openai} · {@code anthropic}
 * @param defaultModel 기본 모델. 기능별 모델이 없는 기능은 이것을 쓴다
 * @param models       기능별 모델(선택). 키는 {@code prediction}·{@code analysis}·{@code summary}·{@code card_plan}·
 *                     {@code report}·{@code analyst}·{@code ingest}. 빈 값은 기본 모델을 따른다
 * @param apiKey       새 API 키(바꿀 때만). 처음 켤 때와 제공자를 바꿀 때는 꼭 넣는다
 * @param password     비밀번호 재확인. 키를 넣거나 제공자를 바꾸거나 처음 켤 때 꼭 넣는다
 */
public record AiSettingUpdateRequest(
        @NotBlank String provider,
        @NotBlank @Size(max = 100) @Pattern(regexp = AiSettingUpdateRequest.MODEL_PATTERN) String defaultModel,
        Map<String, String> models,
        @Size(max = 500) String apiKey,
        String password
) {
    /** 넣은 API 키의 최소 길이. 짧으면 "뒤 4자리"가 곧 원문이 되어 응답에 키가 드러나므로 거절한다(#999 리뷰). */
    public static final int MIN_KEY_LENGTH = 20;

    /** 모델 이름에 쓸 수 있는 글자. 공급자 모델 ID(점·하이픈·밑줄·콜론·빗금)만 받는다. */
    public static final String MODEL_PATTERN = "^[A-Za-z0-9._:/-]{1,100}$";

    /** record 기본 toString은 키와 비밀번호를 찍으므로 가린다. */
    @Override
    public String toString() {
        return "AiSettingUpdateRequest[provider=" + provider + ", defaultModel=" + defaultModel + ", models=" + models
                + ", apiKey=" + (apiKey == null ? "null" : "***") + ", password=" + (password == null ? "null" : "***") + "]";
    }
}
