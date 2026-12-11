package com.telescope.research.company.service;

import com.telescope.research.company.repository.CompanyRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;

/**
 * 회사 표에서 읽는 {@link CompanyCatalog}. 매 호출 DB에서 읽는다(캐시 없음, #899 결정): 표가 작고, 2단계에서 관리자가
 * 바꾸면 바로 반영되게 하려는 것이다.
 */
@Component
@RequiredArgsConstructor
public class JpaCompanyCatalog implements CompanyCatalog {

    private final CompanyRepository repository;

    /** 모든 회사(꺼진 회사 포함)를 목록 순서대로 읽는다. */
    @Override
    @Transactional(readOnly = true)
    public List<CompanyInfo> all() {
        return repository.findAllByOrderByDisplayOrderAscIdAsc().stream().map(CompanyInfo::from).toList();
    }
}
