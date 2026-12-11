package com.telescope.research.company.controller;

import com.telescope.common.response.ApiResponse;
import com.telescope.research.company.dto.CompanyResponse;
import com.telescope.research.company.service.CompanyCatalog;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

/** 대상 회사 조회(#899). 규약은 {@code docs/backend/api-spec.md}의 대상 회사 절. */
@RestController
@RequestMapping("/api/v1/companies")
@RequiredArgsConstructor
public class CompanyController {

    private final CompanyCatalog companies;

    /** 켜진 회사 목록(목록 순서). 로그인한 사용자 모두가 본다. 화면의 회사 선택·표시에 쓴다. */
    @GetMapping
    public ApiResponse<List<CompanyResponse>> list() {
        return ApiResponse.success(companies.enabled().stream().map(CompanyResponse::from).toList());
    }
}
