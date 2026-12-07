package com.telescope.research.cardplan.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.response.ApiResponse;
import com.telescope.research.cardplan.dto.CardPlanResponse;
import com.telescope.research.cardplan.dto.CardPlanStartRequest;
import com.telescope.research.cardplan.dto.CardPlanStartResponse;
import com.telescope.research.cardplan.dto.CardPlanSummaryResponse;
import com.telescope.research.cardplan.service.CardPlanService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

/**
 * 프롬프트 카드 구성 시작과 결과 조회(#527). 인그레스는 {@code /api}의 나머지 경로를 research로 보낸다.
 * 규약은 {@code docs/backend/api-spec.md} 7.7, 설계는 {@code docs/backend/card-plan.md}.
 */
@RestController
@RequestMapping("/api/v1/card-plans")
@RequiredArgsConstructor
public class CardPlanController {

    private final CardPlanService cardPlanService;
    private final CurrentUserProvider currentUser;

    /** 문장으로 카드 배치안 만들기를 시작한다. 소유자·편집만(보기 권한은 {@code 403 K002}). */
    @PostMapping
    @ResponseStatus(HttpStatus.ACCEPTED)
    public ApiResponse<CardPlanStartResponse> start(@Valid @RequestBody CardPlanStartRequest request) {
        return ApiResponse.success(cardPlanService.start(currentUser.currentUserId(), request));
    }

    /** 캔버스의 카드 구성 목록(최근 순). 그 캔버스를 볼 수 있는 사람 모두가 본다. 배치안 본문은 싣지 않는다. */
    @GetMapping
    public ApiResponse<List<CardPlanSummaryResponse>> list(@RequestParam Long canvasId) {
        return ApiResponse.success(cardPlanService.list(currentUser.currentUserId(), canvasId));
    }

    /** 카드 구성 하나(범위를 다시 확인한 배치안 포함). 그 캔버스를 볼 수 있는 사람 모두가 본다. */
    @GetMapping("/{id}")
    public ApiResponse<CardPlanResponse> get(@PathVariable Long id) {
        return ApiResponse.success(cardPlanService.get(currentUser.currentUserId(), id));
    }
}
