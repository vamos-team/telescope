package com.telescope.auth.user.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/**
 * 토큰 재발급 · 로그아웃 요청(#541).
 *
 * @param refreshToken 로그인 · 재발급 응답의 {@code refreshToken}
 */
public record RefreshRequest(@NotBlank @Size(max = 200) String refreshToken) {
}
