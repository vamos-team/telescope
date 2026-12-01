package com.telescope.research.prediction.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.response.ApiResponse;
import com.telescope.research.prediction.dto.PredictionStartResponse;
import com.telescope.research.prediction.service.PredictionService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

/**
 * 질문 생성(질문 버튼). 경로는 인그레스가 research로 보내는 {@code /api/v1/analyses} 아래다(analysis.md A5).
 * 결과는 분석 하나 조회({@code GET /api/v1/analyses/{id}})의 {@code questions}로 본다. 규약은 {@code docs/backend/api-spec.md} 7.6.
 */
@RestController
@RequestMapping("/api/v1/analyses")
@RequiredArgsConstructor
public class PredictionController {

    private final PredictionService predictionService;
    private final CurrentUserProvider currentUser;

    /** 분석 결과에서 근거가 충분한 주장만 골라 질문 생성을 시작한다. 소유자·편집만(보기 권한은 {@code 403 K002}). */
    @PostMapping("/{id}/questions")
    @ResponseStatus(HttpStatus.ACCEPTED)
    public ApiResponse<PredictionStartResponse> start(@PathVariable Long id) {
        return ApiResponse.success(predictionService.start(currentUser.currentUserId(), id));
    }
}
