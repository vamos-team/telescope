package com.telescope.research.dashboard.controller;

import com.telescope.common.response.ApiResponse;
import com.telescope.research.dashboard.dto.DashboardResponse;
import com.telescope.research.dashboard.dto.FinancialMetricsQuery;
import com.telescope.research.dashboard.dto.MetricKeyResponse;
import com.telescope.research.dashboard.service.DashboardService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.ModelAttribute;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

/**
 * 계정별·분기별 재무 수치 공개 조회(#540). 사용자 토큰으로 회사·계정·기간을 골라 부르는 클라이언트(터미널 도구 등)용이다.
 * 계산은 대시보드와 같은 retrieval 지표 조회를 쓰고, 활성 판은 서버가 정한다. 규약은 {@code docs/backend/api-spec.md} 6.1.
 */
@RestController
@RequestMapping("/api/v1/financials")
@RequiredArgsConstructor
public class FinancialMetricsController {

    private final DashboardService service;

    /** 고른 회사·계정·기간의 수치. 응답은 대시보드와 같은 모양이고 {@code dataset.dataVersionId}에 판 번호가 있다. 권한: 로그인한 사용자. */
    @GetMapping("/metrics")
    public ApiResponse<DashboardResponse> metrics(@Valid @ModelAttribute FinancialMetricsQuery query) {
        return ApiResponse.success(service.metrics(query));
    }

    /** 쓸 수 있는 계정 키 목록. 클라이언트가 키를 추측하지 않게 한다. 권한: 로그인한 사용자. */
    @GetMapping("/metrics/keys")
    public ApiResponse<List<MetricKeyResponse>> metricKeys() {
        return ApiResponse.success(service.metricKeys());
    }
}
