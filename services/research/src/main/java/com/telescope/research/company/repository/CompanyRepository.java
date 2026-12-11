package com.telescope.research.company.repository;

import com.telescope.research.company.entity.Company;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

import java.util.List;
import java.util.Optional;

public interface CompanyRepository extends JpaRepository<Company, Long> {

    /** 모든 회사(꺼진 회사 포함)를 목록 순서대로. */
    List<Company> findAllByOrderByDisplayOrderAscIdAsc();

    /** DART 고유번호로 찾는다. 관리자 수정의 경로 키다(#902). */
    Optional<Company> findByCorpCode(String corpCode);

    /** 가장 큰 목록 순서. 회사가 없으면 0. 새 회사를 맨 뒤에 둘 때 쓴다. */
    @Query("select coalesce(max(c.displayOrder), 0) from Company c")
    int maxDisplayOrder();
}
