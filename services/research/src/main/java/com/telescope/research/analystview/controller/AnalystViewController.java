package com.telescope.research.analystview.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.response.ApiResponse;
import com.telescope.common.web.RequestSource;
import com.telescope.research.analystview.dto.AnalystViewListItem;
import com.telescope.research.analystview.dto.AnalystViewResponse;
import com.telescope.research.analystview.dto.AnalystViewStartRequest;
import com.telescope.research.analystview.dto.AnalystViewStartResponse;
import com.telescope.research.analystview.service.AnalystViewService;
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
 * 애널리스트 Agent 시작과 결과 조회(#657). 인그레스는 {@code /api}의 나머지 경로를 research로 보낸다.
 * 규약은 {@code docs/backend/api-spec.md} 7.10, 결정은 {@code docs/backend/analyst-view.md}.
 */
@RestController
@RequestMapping("/api/v1/analyst-views")
@RequiredArgsConstructor
public class AnalystViewController {

    private final AnalystViewService analystViewService;
    private final CurrentUserProvider currentUser;

    /**
     * 고른 카드와 대상 회사로 애널리스트 Agent를 시작한다. 소유자·편집만(보기 권한은 {@code 403 K002}). 보낸 곳은 정리와 같은
     * 규칙({@code X-Client-Source}, 없으면 {@code User-Agent})으로 남긴다.
     */
    @PostMapping
    @ResponseStatus(HttpStatus.ACCEPTED)
    public ApiResponse<AnalystViewStartResponse> start(
            @Valid @RequestBody AnalystViewStartRequest request,
            @RequestHeader(name = RequestSource.HEADER, required = false) String clientSource,
            @RequestHeader(name = HttpHeaders.USER_AGENT, required = false) String userAgent) {
        return ApiResponse.success(analystViewService.start(currentUser.currentUserId(), request,
                RequestSource.resolve(clientSource, userAgent)));
    }

    /** 캔버스의 애널리스트 Agent 목록(최근 순). 그 캔버스를 볼 수 있는 사람 모두가 본다. 결과 본문은 싣지 않는다. */
    @GetMapping
    public ApiResponse<List<AnalystViewListItem>> list(@RequestParam Long canvasId) {
        return ApiResponse.success(analystViewService.list(currentUser.currentUserId(), canvasId));
    }

    /** 애널리스트 Agent 하나(다시 확인한 결과와 근거 카드 스냅샷 포함). 그 캔버스를 볼 수 있는 사람 모두가 본다. */
    @GetMapping("/{id}")
    public ApiResponse<AnalystViewResponse> get(@PathVariable Long id) {
        return ApiResponse.success(analystViewService.get(currentUser.currentUserId(), id));
    }
}
