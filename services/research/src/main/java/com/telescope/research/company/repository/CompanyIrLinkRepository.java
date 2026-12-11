package com.telescope.research.company.repository;

import com.telescope.research.company.entity.CompanyIrLink;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;

public interface CompanyIrLinkRepository extends JpaRepository<CompanyIrLink, Long> {

    /** 한 회사의 링크를 분기 순서대로. */
    List<CompanyIrLink> findAllByCompanyIdOrderByFiscalPeriodAsc(Long companyId);

    /** 회사·분기의 링크. */
    Optional<CompanyIrLink> findByCompanyIdAndFiscalPeriod(Long companyId, String fiscalPeriod);

    /** 모든 링크를 회사·분기 순서대로. 적재 요청을 만들 때 쓴다. */
    List<CompanyIrLink> findAllByOrderByCompanyIdAscFiscalPeriodAsc();
}
