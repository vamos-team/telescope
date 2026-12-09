package com.telescope.research.summary.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.response.ApiResponse;
import com.telescope.common.web.RequestSource;
import com.telescope.research.summary.dto.SummaryListItem;
import com.telescope.research.summary.dto.SummaryResponse;
import com.telescope.research.summary.dto.SummaryStartRequest;
import com.telescope.research.summary.dto.SummaryStartResponse;
import com.telescope.research.summary.service.SummaryService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

/**
 * 정리 시작과 결과 조회(#630). 인그레스는 {@code /api}의 나머지 경로를 research로 보낸다.
 * 규약은 {@code docs/backend/api-spec.md} 7.9, 설계는 {@code docs/ai/agent-summary.md} 7·8장.
 */
@RestController
@RequestMapping("/api/v1/summaries")
@RequiredArgsConstructor
public class SummaryController {

    private final SummaryService summaryService;
    private final CurrentUserProvider currentUser;

    /**
     * 고른 카드와 지시로 정리를 시작한다. 소유자·편집만(보기 권한은 {@code 403 K002}). 보낸 곳은 {@code X-Client-Source}
     * (없으면 {@code User-Agent}가 {@code stela/}로 시작할 때 {@code stela})로 남긴다(canvas와 같은 규칙).
     */
    @PostMapping
    @ResponseStatus(HttpStatus.ACCEPTED)
    public ApiResponse<SummaryStartResponse> start(
            @Valid @RequestBody SummaryStartRequest request,
            @RequestHeader(name = RequestSource.HEADER, required = false) String clientSource,
            @RequestHeader(name = HttpHeaders.USER_AGENT, required = false) String userAgent) {
        return ApiResponse.success(summaryService.start(currentUser.currentUserId(), request,
                RequestSource.resolve(clientSource, userAgent)));
    }

    /** 캔버스의 정리 목록(최근 순). 그 캔버스를 볼 수 있는 사람 모두가 본다. 결과 본문은 싣지 않는다. */
    @GetMapping
    public ApiResponse<List<SummaryListItem>> list(@RequestParam Long canvasId) {
        return ApiResponse.success(summaryService.list(currentUser.currentUserId(), canvasId));
    }

    /** 정리 하나(cite를 다시 확인한 결과와 근거 카드 스냅샷 포함). 그 캔버스를 볼 수 있는 사람 모두가 본다. */
    @GetMapping("/{id}")
    public ApiResponse<SummaryResponse> get(@PathVariable Long id) {
        return ApiResponse.success(summaryService.get(currentUser.currentUserId(), id));
    }
}
