package com.telescope.research.analysis.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.response.ApiResponse;
import com.telescope.research.analysis.dto.AnalysisStartRequest;
import com.telescope.research.analysis.dto.AnalysisStartResponse;
import com.telescope.research.analysis.service.AnalysisService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

/**
 * 분석(검토) 시작과 결과 조회. 경로는 인그레스가 research로 보내는 {@code /api/v1/analyses}다(analysis.md A5).
 * 규약은 {@code docs/backend/api-spec.md}의 분석 절.
 */
@RestController
@RequestMapping("/api/v1/analyses")
@RequiredArgsConstructor
public class AnalysisController {

    private final AnalysisService analysisService;
    private final CurrentUserProvider currentUser;

    /** 캔버스의 지금 상태로 분석을 시작한다. 소유자·편집만(보기 권한은 {@code 403 K002}). */
    @PostMapping
    @ResponseStatus(HttpStatus.ACCEPTED)
    public ApiResponse<AnalysisStartResponse> start(@Valid @RequestBody AnalysisStartRequest request) {
        return ApiResponse.success(analysisService.start(currentUser.currentUserId(), request));
    }
}
