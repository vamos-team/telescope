package com.telescope.auth.user.dto;

/**
 * 비밀번호 재확인 결과(#986).
 *
 * @param matched 비밀번호가 맞고 승인된 회원이면 {@code true}
 */
public record PasswordCheckResponse(boolean matched) {
}
