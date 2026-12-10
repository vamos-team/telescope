package com.telescope.research.report.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.response.ApiResponse;
import com.telescope.common.web.RequestSource;
import com.telescope.research.report.dto.ReportListItem;
import com.telescope.research.report.dto.ReportResponse;
import com.telescope.research.report.dto.ReportStartRequest;
import com.telescope.research.report.dto.ReportStartResponse;
import com.telescope.research.report.service.ReportService;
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
 * 보고서 생성 시작과 결과 조회(#830). 인그레스는 {@code /api}의 나머지 경로를 research로 보낸다.
 * 규약은 {@code docs/backend/api-spec.md} 7.12, 설계는 {@code docs/ai/agent-report.md}.
 */
@RestController
@RequestMapping("/api/v1/reports")
@RequiredArgsConstructor
public class ReportController {

    private final ReportService reportService;
    private final CurrentUserProvider currentUser;

    /**
     * 고른 묶음마다 보고서 생성을 시작한다. 소유자·편집만(보기 권한은 {@code 403 K002}). 보낸 곳은 정리와 같은 규칙
     * ({@code X-Client-Source}, 없으면 {@code User-Agent})으로 남긴다.
     */
    @PostMapping
    @ResponseStatus(HttpStatus.ACCEPTED)
    public ApiResponse<ReportStartResponse> start(
            @Valid @RequestBody ReportStartRequest request,
            @RequestHeader(name = RequestSource.HEADER, required = false) String clientSource,
            @RequestHeader(name = HttpHeaders.USER_AGENT, required = false) String userAgent) {
        return ApiResponse.success(reportService.start(currentUser.currentUserId(), request,
                RequestSource.resolve(clientSource, userAgent)));
    }

    /** 캔버스의 보고서 목록(최근 순). 그 캔버스를 볼 수 있는 사람 모두가 본다. 결과 본문은 싣지 않는다. */
    @GetMapping
    public ApiResponse<List<ReportListItem>> list(@RequestParam Long canvasId) {
        return ApiResponse.success(reportService.list(currentUser.currentUserId(), canvasId));
    }

    /** 보고서 하나(묶음마다 다시 확인한 결과 포함). 그 캔버스를 볼 수 있는 사람 모두가 본다. */
    @GetMapping("/{id}")
    public ApiResponse<ReportResponse> get(@PathVariable Long id) {
        return ApiResponse.success(reportService.get(currentUser.currentUserId(), id));
    }
}
