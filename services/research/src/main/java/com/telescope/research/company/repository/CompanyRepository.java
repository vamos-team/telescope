package com.telescope.research.company.repository;

import com.telescope.research.company.entity.Company;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface CompanyRepository extends JpaRepository<Company, Long> {

    /** 모든 회사(꺼진 회사 포함)를 목록 순서대로. */
    List<Company> findAllByOrderByDisplayOrderAscIdAsc();
}
