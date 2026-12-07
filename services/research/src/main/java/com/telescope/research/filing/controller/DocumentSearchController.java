package com.telescope.research.filing.controller;

import com.telescope.common.response.ApiResponse;
import com.telescope.research.filing.dto.DocumentSearchQuery;
import com.telescope.research.filing.dto.DocumentSearchResponse;
import com.telescope.research.filing.service.DocumentSearchService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.ModelAttribute;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * 공용 문서 내용 검색(#539). 사용자 토큰으로 "이런 내용이 어느 문서에 있나"를 찾는 클라이언트(터미널 도구 포함)용이다.
 * 규약은 {@code docs/backend/api-spec.md} 6.1, retrieval 계약은 {@code docs/backend/filing.md} "#539" 절.
 */
@RestController
@RequestMapping("/api/v1/documents")
@RequiredArgsConstructor
public class DocumentSearchController {

    private final DocumentSearchService service;

    /** 질문 문장과 가까운 공용 문서 조각. 권한: 로그인한 사용자. */
    @GetMapping("/search")
    public ApiResponse<DocumentSearchResponse> search(@Valid @ModelAttribute DocumentSearchQuery query) {
        return ApiResponse.success(service.search(query));
    }
}
