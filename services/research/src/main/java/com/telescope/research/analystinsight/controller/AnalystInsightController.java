package com.telescope.research.analystinsight.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.response.ApiResponse;
import com.telescope.research.analystinsight.dto.AnalystInsightGenerateRequest;
import com.telescope.research.analystinsight.dto.AnalystInsightResponse;
import com.telescope.research.analystinsight.dto.AnalystInsightStarted;
import com.telescope.research.analystinsight.service.AnalystInsightService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

/**
 * 둘러보기 연간 애널리스트 Agent 조회와 관리자 실행(#669). 규약은 {@code docs/backend/api-spec.md} 7.11.
 */
@RestController
@RequestMapping("/api/v1/analyst-insights")
@RequiredArgsConstructor
public class AnalystInsightController {

    private final AnalystInsightService service;
    private final CurrentUserProvider currentUser;

    /** 회사·연도의 결과와 상태. 로그인한 사용자 모두가 본다. 저장된 결과만 읽고 새로 만들지 않는다. */
    @GetMapping
    public ApiResponse<AnalystInsightResponse> get(@RequestParam String company, @RequestParam Integer year) {
        return ApiResponse.success(service.get(company, year));
    }

    /** 관리자 실행. 지금 활성 판으로 고른 회사·연도(비우면 전체)를 만든다. 이미 있거나 진행 중이면 건너뛴다. */
    @PostMapping("/runs")
    @ResponseStatus(HttpStatus.ACCEPTED)
    @PreAuthorize("hasRole('ADMIN')")
    public ApiResponse<List<AnalystInsightStarted>> generate(@RequestBody(required = false) AnalystInsightGenerateRequest request) {
        AnalystInsightGenerateRequest r = request == null ? new AnalystInsightGenerateRequest(null, null) : request;
        return ApiResponse.success(service.generateByAdmin(currentUser.currentUserId(), r.company(), r.year()));
    }
}
