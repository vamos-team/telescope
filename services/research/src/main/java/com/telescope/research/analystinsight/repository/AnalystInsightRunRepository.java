package com.telescope.research.analystinsight.repository;

import com.telescope.research.analystinsight.entity.AnalystInsightRun;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.List;
import java.util.Optional;

/** 둘러보기 연간 애널리스트 Agent 실행 저장소(#669). */
public interface AnalystInsightRunRepository extends JpaRepository<AnalystInsightRun, Long> {

    /** 작업에 연결된 실행. 결과 저장에 쓴다. */
    Optional<AnalystInsightRun> findByJobId(Long jobId);

    /** 회사·연도·판의 실행을 최근 것부터. 조회와 중복 생성 확인에 쓴다. */
    List<AnalystInsightRun> findByCompanyAndYearAndDataVersionIdOrderByIdDesc(String company, Integer year,
                                                                              Long dataVersionId);

    /**
     * 회사·연도·판의 생성을 한 줄로 세우는 트랜잭션 잠금(PostgreSQL advisory lock). 배치와 관리자 실행이 겹쳐도 진행 중 실행이
     * 둘 생기지 않게 한다.
     */
    @Query(value = "select 1 from pg_advisory_xact_lock(hashtext('analyst_insight_start:' || :key))", nativeQuery = true)
    Integer lockStart(@Param("key") String key);
}
