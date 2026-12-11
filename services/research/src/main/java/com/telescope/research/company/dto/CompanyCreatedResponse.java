package com.telescope.research.company.dto;

/**
 * 관리자 회사 추가 응답(#902). 추가한 회사와 함께 적재 시간·CPU 확인 안내를 싣는다({@code company-master.md} 2장).
 *
 * @param company 추가한 회사
 * @param notice  관리자에게 보일 안내 문구
 */
public record CompanyCreatedResponse(CompanyAdminResponse company, String notice) {
}
