package com.telescope.auth.user.dto;

import jakarta.validation.constraints.NotBlank;

/**
 * 비밀번호 재확인 요청(#986). research가 관리자 AI 설정의 키 등록·제공자 변경·끄기 전에 보낸다.
 *
 * @param password 사용자가 다시 입력한 비밀번호. 로그·오류 문구에 남기지 않는다
 */
public record PasswordCheckRequest(@NotBlank String password) {

    /** record 기본 toString은 비밀번호를 찍으므로 가린다. */
    @Override
    public String toString() {
        return "PasswordCheckRequest[password=***]";
    }
}
