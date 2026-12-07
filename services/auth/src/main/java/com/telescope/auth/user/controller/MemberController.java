package com.telescope.auth.user.controller;

import com.telescope.auth.user.dto.MemberResponse;
import com.telescope.auth.user.entity.UserStatus;
import com.telescope.auth.user.service.UserService;
import com.telescope.common.response.ApiResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

/**
 * 회원 관리 API(#228, #515). 관리자만 전체 회원과 승인 대기 회원을 보고 가입을 승인·거절하고 회원을 강퇴한다. 규약은 {@code docs/backend/api-spec.md} 3장.
 * 경로를 {@code /api/v1/users} 아래에 두어 Ingress가 그대로 auth 서비스로 보낸다.
 */
@RestController
@RequestMapping("/api/v1/users")
@RequiredArgsConstructor
@PreAuthorize("hasRole('ADMIN')")
public class MemberController {

    private final UserService userService;

    /** 회원 목록. {@code status}(PENDING·APPROVED·REJECTED·REMOVED)를 주면 그 상태만, 없으면 전체를 최근 가입순으로. 권한: 관리자. */
    @GetMapping("/members")
    public ApiResponse<List<MemberResponse>> members(@RequestParam(required = false) UserStatus status) {
        return ApiResponse.success(userService.members(status));
    }

    /** 가입 승인. 이미 승인된 회원이면 그대로 200. 권한: 관리자. */
    @PostMapping("/{id}/approve")
    public ApiResponse<MemberResponse> approve(@PathVariable Long id) {
        return ApiResponse.success(userService.approve(id));
    }

    /** 가입 거절(#515). 승인 대기 회원만. 이미 거절됐으면 그대로 200. 권한: 관리자. */
    @PostMapping("/{id}/reject")
    public ApiResponse<MemberResponse> reject(@PathVariable Long id) {
        return ApiResponse.success(userService.reject(id));
    }

    /** 강퇴(#515). 승인된 일반 회원만(관리자 제외). 이미 강퇴됐으면 그대로 200. 권한: 관리자. */
    @PostMapping("/{id}/remove")
    public ApiResponse<MemberResponse> remove(@PathVariable Long id) {
        return ApiResponse.success(userService.remove(id));
    }
}
