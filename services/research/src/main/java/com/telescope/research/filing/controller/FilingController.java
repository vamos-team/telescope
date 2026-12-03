package com.telescope.research.filing.controller;

import com.telescope.common.response.ApiResponse;
import com.telescope.research.filing.dto.FilingSearchItem;
import com.telescope.research.filing.dto.FilingSearchQuery;
import com.telescope.research.filing.dto.FilingTableResponse;
import com.telescope.research.filing.service.FilingService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.ModelAttribute;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

/** 공용 공시의 읽기 API. JWT 인증은 공통 보안 필터가 강제한다. */
@RestController
@RequestMapping("/api/v1/filings")
@RequiredArgsConstructor
public class FilingController {
    private final FilingService service;

    @GetMapping("/tables/{tableId}")
    public ApiResponse<FilingTableResponse> table(@PathVariable String tableId) {
        return ApiResponse.success(service.table(tableId));
    }

    @GetMapping("/search")
    public ApiResponse<List<FilingSearchItem>> search(@Valid @ModelAttribute FilingSearchQuery query) {
        return ApiResponse.success(service.search(query.q()));
    }
}
