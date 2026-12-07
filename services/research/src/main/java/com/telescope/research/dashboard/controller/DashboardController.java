package com.telescope.research.dashboard.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.response.ApiResponse;
import com.telescope.research.dashboard.dto.ChartRequest;
import com.telescope.research.dashboard.dto.ChartSpecResponse;
import com.telescope.research.dashboard.dto.DashboardQuery;
import com.telescope.research.dashboard.dto.DashboardResponse;
import com.telescope.research.dashboard.service.DashboardService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.ModelAttribute;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/dashboard")
@RequiredArgsConstructor
public class DashboardController {
    private final DashboardService service;
    private final CurrentUserProvider currentUser;

    @GetMapping
    public ApiResponse<DashboardResponse> get(@Valid @ModelAttribute DashboardQuery query) {
        return ApiResponse.success(service.get(query));
    }

    /**
     * 회사 재무 차트(ChartSpec v1). 조회지만 요청 인자가 많아 retrieval 입구처럼 POST로 받는다.
     * {@code analysisId}가 있으면 그 분석 당시의 판·기준 시점으로 그린다(#482, 그 캔버스 보기 권한 이상).
     */
    @PostMapping("/charts")
    public ApiResponse<ChartSpecResponse> chart(@Valid @RequestBody ChartRequest request) {
        return ApiResponse.success(service.chart(currentUser.currentUserId(), request));
    }
}
