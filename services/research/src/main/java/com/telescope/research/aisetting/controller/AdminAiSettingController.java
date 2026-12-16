package com.telescope.research.aisetting.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.response.ApiResponse;
import com.telescope.research.aisetting.dto.AiSettingDisableRequest;
import com.telescope.research.aisetting.dto.AiSettingHistoryResponse;
import com.telescope.research.aisetting.dto.AiSettingResponse;
import com.telescope.research.aisetting.dto.AiSettingTestRequest;
import com.telescope.research.aisetting.dto.AiSettingTestResponse;
import com.telescope.research.aisetting.dto.AiSettingUpdateRequest;
import com.telescope.research.aisetting.service.AiSettingService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

/**
 * 관리자 AI 설정(#986). 관리자만 쓴다. API 키는 쓰기 전용이라 어떤 응답에도 원문이 없다.
 * 규약은 {@code docs/backend/api-spec.md} 6.2, 설계는 {@code docs/backend/admin-ai-settings.md}.
 */
@RestController
@RequestMapping("/api/v1/admin/ai-settings")
@PreAuthorize("hasRole('ADMIN')")
@RequiredArgsConstructor
public class AdminAiSettingController {

    private final AiSettingService service;
    private final CurrentUserProvider currentUser;

    /** 지금 설정(출처 admin·env, 키 뒤 4자리). */
    @GetMapping
    public ApiResponse<AiSettingResponse> current() {
        return ApiResponse.success(service.current());
    }

    /** 새 설정 버전을 저장한다. 키를 넣거나 제공자를 바꾸면 비밀번호가 필요하다. */
    @PutMapping
    public ApiResponse<AiSettingResponse> update(@Valid @RequestBody AiSettingUpdateRequest request) {
        return ApiResponse.success(service.update(currentUser.currentUserId(), request));
    }

    /** 관리자 설정을 끈다(키 폐기, env로 돈다). 비밀번호가 필요하다. 본문을 버리는 프록시가 있어 DELETE 대신 POST로 받는다. */
    @PostMapping("/disable")
    public ApiResponse<AiSettingResponse> disable(@Valid @RequestBody AiSettingDisableRequest request) {
        return ApiResponse.success(service.disable(currentUser.currentUserId(), request));
    }

    /** 저장 전 연결 확인. ai가 짧은 호출을 해 보고 결과만 돌려준다. */
    @PostMapping("/test")
    public ApiResponse<AiSettingTestResponse> test(@Valid @RequestBody AiSettingTestRequest request) {
        return ApiResponse.success(service.test(request));
    }

    /** 설정 버전 이력(최근 100개). */
    @GetMapping("/history")
    public ApiResponse<List<AiSettingHistoryResponse>> history() {
        return ApiResponse.success(service.history());
    }
}
