package com.telescope.research.aisetting.dto;

import jakarta.validation.constraints.NotBlank;

/**
 * 관리자 AI 설정 끄기 요청(#986). 끄면 키를 폐기하고 ai는 env(#983)로 돈다.
 *
 * @param password 비밀번호 재확인
 */
public record AiSettingDisableRequest(@NotBlank String password) {

    @Override
    public String toString() {
        return "AiSettingDisableRequest[password=***]";
    }
}
