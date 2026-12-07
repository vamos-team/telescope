package com.telescope.auth.user.controller;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.response.ApiResponse;
import com.telescope.auth.user.dto.UserStatusResponse;
import com.telescope.auth.user.dto.UserSummary;
import com.telescope.auth.user.service.UserService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
@RequestMapping("/internal/v1/users")
@RequiredArgsConstructor
public class InternalUserController {

    static final int MAX_IDS = 500;

    private final UserService userService;

    @GetMapping("/summaries")
    public ApiResponse<List<UserSummary>> summaries(@RequestParam List<Long> ids) {
        if (ids.size() > MAX_IDS) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "ids: 한 번에 " + MAX_IDS + "명까지 조회할 수 있습니다");
        }
        return ApiResponse.success(List.copyOf(userService.summaries(ids).values()));
    }

    /**
     * 회원 상태(#516). canvas · research가 강퇴된 회원의 토큰을 막을 때 부른다. 없는 회원은 {@code 404} {@code C002}.
     * 내부 키가 있어야 한다(이 컨트롤러 전체가 {@code /internal} 아래).
     */
    @GetMapping("/{id}/status")
    public ApiResponse<UserStatusResponse> status(@PathVariable Long id) {
        return ApiResponse.success(userService.status(id));
    }
}
