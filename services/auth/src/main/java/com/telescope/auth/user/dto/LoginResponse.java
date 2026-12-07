package com.telescope.auth.user.dto;

import com.telescope.auth.user.service.RefreshTokenService;
import com.telescope.common.auth.IssuedToken;

/**
 * 로그인 응답.
 *
 * @param tokenType        항상 {@code Bearer}
 * @param expiresIn        액세스 토큰 유효 기간(초)
 * @param refreshToken     리프레시 토큰(#541). 액세스 토큰이 만료되면 {@code POST /api/v1/auth/refresh}로 새로 받는다. 한 번 쓰면 폐기된다
 * @param refreshExpiresIn 리프레시 토큰 유효 기간(초)
 */
public record LoginResponse(String accessToken, String tokenType, long expiresIn, String refreshToken,
                            long refreshExpiresIn, UserResponse user) {

    public static LoginResponse of(IssuedToken token, RefreshTokenService.Issued refresh, UserResponse user) {
        return new LoginResponse(token.accessToken(), "Bearer", token.expiresInSeconds(), refresh.token(),
                refresh.expiresInSeconds(), user);
    }
}
