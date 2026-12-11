package com.telescope.research.company.repository;

import com.telescope.research.company.entity.CompanyIrLink;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;

import java.util.List;
import java.util.Optional;

public interface CompanyIrLinkRepository extends JpaRepository<CompanyIrLink, Long> {

    /** 한 회사의 링크를 분기 순서대로. */
    List<CompanyIrLink> findAllByCompanyIdOrderByFiscalPeriodAsc(Long companyId);

    /** 회사·분기의 링크. */
    Optional<CompanyIrLink> findByCompanyIdAndFiscalPeriod(Long companyId, String fiscalPeriod);

    /** 모든 링크를 회사·분기 순서대로. 적재 요청을 만들 때 쓴다. */
    List<CompanyIrLink> findAllByOrderByCompanyIdAscFiscalPeriodAsc();

    /**
     * 마지막 수집 결과를 남긴다(#945). 읽은 뒤 관리자가 주소를 바꿨으면(주소·주소 시각이 다르면) 아무것도 바꾸지 않는다.
     * 결과 칸만 고쳐 주소 칸을 다시 쓰지 않는다(PR #950 리뷰: 동시에 고친 주소를 되돌리지 않게).
     *
     * @return 고친 행 수(0이면 그사이 주소가 바뀌었거나 지워졌다)
     */
    @Transactional
    @Modifying(flushAutomatically = true)
    @Query("update CompanyIrLink l set l.lastStatus = :status, l.lastReason = :reason, l.lastTriedAt = :at,"
            + " l.lastDataSyncRunId = :runId where l.id = :id and l.url = :url and l.urlSetAt = :urlSetAt")
    int recordResult(@Param("id") Long id, @Param("url") String url, @Param("urlSetAt") LocalDateTime urlSetAt,
                     @Param("status") String status, @Param("reason") String reason, @Param("at") LocalDateTime at,
                     @Param("runId") Long runId);
}
