package com.telescope.research.company.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.response.ApiResponse;
import com.telescope.research.company.dto.CompanyAdminResponse;
import com.telescope.research.company.dto.CompanyCreateRequest;
import com.telescope.research.company.dto.CompanyCreatedResponse;
import com.telescope.research.company.dto.CompanyIrLinkRequest;
import com.telescope.research.company.dto.CompanyIrLinkResponse;
import com.telescope.research.company.dto.CompanyResponse;
import com.telescope.research.company.dto.CompanyUpdateRequest;
import com.telescope.research.company.dto.IndustryResponse;
import com.telescope.research.company.service.CompanyAdminService;
import com.telescope.research.company.service.CompanyCatalog;
import com.telescope.research.company.service.CompanyIrLinkService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

/** 대상 회사 조회(#899)와 관리자 추가·수정·끄기(#902). 규약은 {@code docs/backend/api-spec.md} 6.0. */
@RestController
@RequestMapping("/api/v1/companies")
@RequiredArgsConstructor
public class CompanyController {

    private final CompanyCatalog companies;
    private final CompanyAdminService admin;
    private final CompanyIrLinkService irLinks;
    private final CurrentUserProvider currentUser;

    /** 켜진 회사 목록(목록 순서). 로그인한 사용자 모두가 본다. 화면의 회사 선택·표시에 쓴다. */
    @GetMapping
    public ApiResponse<List<CompanyResponse>> list() {
        return ApiResponse.success(companies.enabled().stream().map(CompanyResponse::from).toList());
    }

    /** 고를 수 있는 업종 목록(#917). 로그인한 사용자 모두가 본다. 관리자 화면의 업종 선택 상자가 쓴다. */
    @GetMapping("/industries")
    public ApiResponse<List<IndustryResponse>> industries() {
        return ApiResponse.success(CompanyAdminService.industries());
    }

    /** 회사의 IR 링크(#914, 분기 순서). 관리자만. */
    @GetMapping("/{corpCode}/ir-links")
    @PreAuthorize("hasRole('ADMIN')")
    public ApiResponse<List<CompanyIrLinkResponse>> irLinks(@PathVariable String corpCode) {
        return ApiResponse.success(irLinks.list(corpCode));
    }

    /** IR 링크를 추가한다(회사·분기마다 하나). 다음 적재부터 수집한다. 관리자만. */
    @PostMapping("/{corpCode}/ir-links")
    @ResponseStatus(HttpStatus.CREATED)
    @PreAuthorize("hasRole('ADMIN')")
    public ApiResponse<CompanyIrLinkResponse> addIrLink(@PathVariable String corpCode,
                                                        @RequestBody CompanyIrLinkRequest request) {
        return ApiResponse.success(irLinks.create(currentUser.currentUserId(), corpCode, request));
    }

    /** IR 링크의 주소·발표일을 고친다. 분기는 못 바꾼다. 관리자만. */
    @PatchMapping("/{corpCode}/ir-links/{fiscalPeriod}")
    @PreAuthorize("hasRole('ADMIN')")
    public ApiResponse<CompanyIrLinkResponse> updateIrLink(@PathVariable String corpCode, @PathVariable String fiscalPeriod,
                                                           @RequestBody CompanyIrLinkRequest request) {
        return ApiResponse.success(irLinks.update(currentUser.currentUserId(), corpCode, fiscalPeriod, request));
    }

    /** IR 링크를 지운다. 이미 받은 자료와 판의 문서는 남는다. 관리자만. */
    @DeleteMapping("/{corpCode}/ir-links/{fiscalPeriod}")
    @PreAuthorize("hasRole('ADMIN')")
    public ApiResponse<Void> deleteIrLink(@PathVariable String corpCode, @PathVariable String fiscalPeriod) {
        irLinks.delete(corpCode, fiscalPeriod);
        return ApiResponse.success(null);
    }

    /** 관리용 목록: 꺼진 회사 포함, 고유번호·별칭·뉴스 검색어·수정 기록까지. 관리자만. */
    @GetMapping(params = "all=true")
    @PreAuthorize("hasRole('ADMIN')")
    public ApiResponse<List<CompanyAdminResponse>> listAll() {
        return ApiResponse.success(admin.listAll());
    }

    /** 회사를 추가한다(켠 상태, 목록 맨 뒤). 응답에 적재 시간·CPU 확인 안내를 싣는다. 관리자만. */
    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    @PreAuthorize("hasRole('ADMIN')")
    public ApiResponse<CompanyCreatedResponse> create(@RequestBody CompanyCreateRequest request) {
        return ApiResponse.success(admin.create(currentUser.currentUserId(), request));
    }

    /** 회사를 고친다(이름·종목코드·별칭·뉴스 검색어·켜기/끄기·순서). 고유번호·짧은 이름은 못 바꾼다. 관리자만. */
    @PatchMapping("/{corpCode}")
    @PreAuthorize("hasRole('ADMIN')")
    public ApiResponse<CompanyAdminResponse> update(@PathVariable String corpCode, @RequestBody CompanyUpdateRequest request) {
        return ApiResponse.success(admin.update(currentUser.currentUserId(), corpCode, request));
    }
}
