package com.telescope.research.dashboard.controller;

import com.telescope.common.response.ApiResponse;
import com.telescope.research.dashboard.dto.DashboardQuery;
import com.telescope.research.dashboard.dto.DashboardResponse;
import com.telescope.research.dashboard.service.DashboardService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.ModelAttribute;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/dashboard")
@RequiredArgsConstructor
public class DashboardController {
    private final DashboardService service;

    @GetMapping
    public ApiResponse<DashboardResponse> get(@Valid @ModelAttribute DashboardQuery query) {
        return ApiResponse.success(service.get(query));
    }
}
