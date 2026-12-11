package com.telescope.research.company.service;

import com.telescope.research.company.entity.Company;
import com.telescope.research.company.repository.CompanyIrLinkRepository;
import com.telescope.research.company.repository.CompanyRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;

/**
 * 회사 표에서 읽는 {@link CompanyCatalog}. 매 호출 DB에서 읽는다(캐시 없음, #899 결정): 표가 작고, 2단계에서 관리자가
 * 바꾸면 바로 반영되게 하려는 것이다.
 */
@Component
@RequiredArgsConstructor
public class JpaCompanyCatalog implements CompanyCatalog {

    private final CompanyRepository repository;
    private final CompanyIrLinkRepository irLinks;

    /** 모든 회사(꺼진 회사 포함)를 목록 순서대로 읽는다. */
    @Override
    @Transactional(readOnly = true)
    public List<CompanyInfo> all() {
        return repository.findAllByOrderByDisplayOrderAscIdAsc().stream().map(CompanyInfo::from).toList();
    }

    /** 회사별 IR 링크를 분기 순서대로 읽는다(#914). 링크가 없는 회사는 맵에 없다. */
    @Override
    @Transactional(readOnly = true)
    public Map<String, List<IrLinkInfo>> irLinksByCorpCode() {
        Map<Long, String> codes = repository.findAll().stream()
                .collect(Collectors.toMap(Company::getId, Company::getCorpCode, (a, b) -> a));
        Map<String, List<IrLinkInfo>> out = new LinkedHashMap<>();
        irLinks.findAllByOrderByCompanyIdAscFiscalPeriodAsc().forEach(l -> {
            String code = codes.get(l.getCompanyId());
            if (code != null) {
                out.computeIfAbsent(code, k -> new ArrayList<>())
                        .add(new IrLinkInfo(l.getFiscalPeriod(), l.getUrl(), l.getPublishedDate()));
            }
        });
        return out;
    }
}
