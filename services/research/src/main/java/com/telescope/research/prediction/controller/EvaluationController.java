package com.telescope.research.prediction.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.response.ApiResponse;
import com.telescope.research.prediction.dto.EvaluationStartResponse;
import com.telescope.research.prediction.service.EvaluationService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

/**
 * 예측 평가(평가하기 버튼, #289). 경로는 인그레스가 research로 보내는 {@code /api/v1/analyses} 아래다(analysis.md A5).
 * 결과는 분석 하나 조회({@code GET /api/v1/analyses/{id}})의 {@code evaluation}으로 본다. 규약은 {@code docs/backend/api-spec.md} 7.8.
 */
@RestController
@RequestMapping("/api/v1/analyses")
@RequiredArgsConstructor
public class EvaluationController {

    private final EvaluationService evaluationService;
    private final CurrentUserProvider currentUser;

    /** 가장 최근 질문 생성 결과를 다음 분기 리포트·실적과 견주는 평가를 시작한다. 소유자·편집만(보기 권한은 {@code 403 K002}). */
    @PostMapping("/{id}/evaluations")
    @ResponseStatus(HttpStatus.ACCEPTED)
    public ApiResponse<EvaluationStartResponse> start(@PathVariable Long id) {
        return ApiResponse.success(evaluationService.start(currentUser.currentUserId(), id));
    }
}
