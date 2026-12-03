package com.telescope.auth.user.controller;

import com.telescope.common.response.ApiResponse;
import com.telescope.auth.user.dto.LoginRequest;
import com.telescope.auth.user.dto.LoginResponse;
import com.telescope.auth.user.dto.SignupRequest;
import com.telescope.auth.user.dto.UserResponse;
import com.telescope.auth.user.service.AuthService;
import io.swagger.v3.oas.annotations.security.SecurityRequirements;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

/** 회원가입·로그인 API. 규약은 {@code docs/backend/api-spec.md} 3장. 로그아웃은 서버 호출 없이 화면이 토큰을 버린다. */
@RestController
@RequestMapping("/api/v1/auth")
@RequiredArgsConstructor
public class AuthController {

    private final AuthService authService;

    /** 사번·비밀번호로 로그인하고 액세스 토큰을 받는다. 권한: 누구나(인증 전). */
    @SecurityRequirements // Swagger에 토큰이 필요 없는 API로 표시
    @PostMapping("/login")
    public ApiResponse<LoginResponse> login(@Valid @RequestBody LoginRequest request) {
        return ApiResponse.success(authService.login(request));
    }

    /** 회원가입한다. 승인 대기로 저장하고 토큰은 주지 않는다(관리자 승인 후 로그인). 역할은 항상 {@code USER}. 권한: 누구나(인증 전). */
    @SecurityRequirements // Swagger에 토큰이 필요 없는 API로 표시
    @PostMapping("/signup")
    @ResponseStatus(HttpStatus.CREATED)
    public ApiResponse<UserResponse> signup(@Valid @RequestBody SignupRequest request) {
        return ApiResponse.success(authService.signup(request));
    }
}
