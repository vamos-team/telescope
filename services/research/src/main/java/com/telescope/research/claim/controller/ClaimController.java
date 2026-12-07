package com.telescope.research.claim.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.response.ApiResponse;
import com.telescope.research.claim.dto.ClaimResponse;
import com.telescope.research.claim.dto.ClaimStartRequest;
import com.telescope.research.claim.dto.ClaimStartResponse;
import com.telescope.research.claim.dto.ClaimSummaryResponse;
import com.telescope.research.claim.service.ClaimService;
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
 * 주장 만들기 시작과 결과 조회(#498). 인그레스는 {@code /api}의 나머지 경로를 research로 보낸다.
 * 규약은 {@code docs/backend/api-spec.md}의 주장 만들기 절.
 */
@RestController
@RequestMapping("/api/v1/claims")
@RequiredArgsConstructor
public class ClaimController {

    private final ClaimService claimService;
    private final CurrentUserProvider currentUser;

    /** 고른 카드와 주장 방향으로 주장을 만든다. 소유자·편집만(보기 권한은 {@code 403 K002}). */
    @PostMapping
    @ResponseStatus(HttpStatus.ACCEPTED)
    public ApiResponse<ClaimStartResponse> start(@Valid @RequestBody ClaimStartRequest request) {
        return ApiResponse.success(claimService.start(currentUser.currentUserId(), request));
    }

    /** 캔버스의 주장 실행 목록(최근 순). 그 캔버스를 볼 수 있는 사람 모두가 본다. 결과 본문은 싣지 않는다. */
    @GetMapping
    public ApiResponse<List<ClaimSummaryResponse>> list(@RequestParam Long canvasId) {
        return ApiResponse.success(claimService.list(currentUser.currentUserId(), canvasId));
    }

    /** 주장 실행 하나(근거 재확인을 거친 결과 포함). 그 캔버스를 볼 수 있는 사람 모두가 본다. */
    @GetMapping("/{id}")
    public ApiResponse<ClaimResponse> get(@PathVariable Long id) {
        return ApiResponse.success(claimService.get(currentUser.currentUserId(), id));
    }
}
