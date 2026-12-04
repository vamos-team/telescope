package com.telescope.research.filing.controller;

import com.telescope.common.response.ApiResponse;
import com.telescope.research.filing.dto.FilingDocumentTable;
import com.telescope.research.filing.dto.FilingNoteQuery;
import com.telescope.research.filing.dto.FilingNoteTable;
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

    /** 주석 번호로 주석 표를 찾는다. 한 번호에 표가 여럿일 수 있어 목록이고, 없으면 빈 목록이다(#418). */
    @GetMapping("/tables")
    public ApiResponse<List<FilingNoteTable>> noteTables(@Valid @ModelAttribute FilingNoteQuery query) {
        return ApiResponse.success(service.noteTables(query));
    }

    /** 공시 원문·IR 자료 안의 표(검산하지 않은 글자 그대로). 번호의 {@code #}은 {@code %23}으로 보낸다(#436). */
    @GetMapping("/document-tables/{tableId}")
    public ApiResponse<FilingDocumentTable> documentTable(@PathVariable String tableId) {
        return ApiResponse.success(service.documentTable(tableId));
    }

    @GetMapping("/search")
    public ApiResponse<List<FilingSearchItem>> search(@Valid @ModelAttribute FilingSearchQuery query) {
        return ApiResponse.success(service.search(query.q()));
    }
}
