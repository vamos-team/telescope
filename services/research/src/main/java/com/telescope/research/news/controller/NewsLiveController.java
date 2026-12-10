package com.telescope.research.news.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.response.ApiResponse;
import com.telescope.research.news.dto.NewsLiveSearchResponse;
import com.telescope.research.news.dto.NewsPinRequest;
import com.telescope.research.news.dto.NewsPinResponse;
import com.telescope.research.news.dto.NewsThumbnailsRequest;
import com.telescope.research.news.dto.NewsThumbnailsResponse;
import com.telescope.research.news.service.NewsLiveService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

/**
 * 네이버 뉴스 실시간 검색과 기사 고르기(#686). 규약은 {@code docs/backend/api-spec.md} 7.3 "뉴스 실시간 검색".
 */
@RestController
@RequestMapping("/api/v1/news/live")
@RequiredArgsConstructor
public class NewsLiveController {

    private final NewsLiveService service;
    private final CurrentUserProvider currentUser;

    /**
     * 네이버 뉴스를 그 자리에서 찾는다(저장 안 함). 정렬은 {@code date}(기본) · {@code sim}(#733). 로그인한 사용자 모두.
     * {@code company}는 선택이다(#799, #734 B안): 없으면 서버가 검색어(q)에서 회사를 찾는다. 찾지 못하면 응답 {@code company}가
     * {@code null}이고 {@code items}는 빈 목록이다.
     */
    @GetMapping
    public ApiResponse<NewsLiveSearchResponse> search(@RequestParam(required = false) String company,
                                                      @RequestParam("q") String query,
                                                      @RequestParam(required = false) String sort) {
        return ApiResponse.success(service.search(currentUser.currentUserId(), company, query, sort));
    }

    /**
     * 실시간 검색 결과 기사 주소에서 썸네일을 찾아 돌려준다(#820·#821). 로그인한 사용자 모두. 저장하지 않는다.
     * 화면은 검색 결과를 먼저 보여 준 뒤 이 API로 썸네일을 채운다. 목록 밖·못 받은 주소는 {@code imageUrl}이 {@code null}이다.
     */
    @PostMapping("/thumbnails")
    public ApiResponse<NewsThumbnailsResponse> thumbnails(@Valid @RequestBody NewsThumbnailsRequest request) {
        return ApiResponse.success(service.thumbnails(currentUser.currentUserId(), request.urls()));
    }

    /** 고른 기사를 다음 적재 배치에서 판에 넣도록 남긴다. 로그인한 사용자 모두. */
    @PostMapping("/pins")
    @ResponseStatus(HttpStatus.ACCEPTED)
    public ApiResponse<NewsPinResponse> pin(@Valid @RequestBody NewsPinRequest request) {
        return ApiResponse.success(service.pin(currentUser.currentUserId(), request));
    }
}
