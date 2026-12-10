package com.telescope.research.report.repository;

import com.telescope.research.report.entity.Report;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.List;

/** 보고서 저장소(#830). */
public interface ReportRepository extends JpaRepository<Report, Long> {

    /** 캔버스의 보고서를 최근 것부터. 목록과 진행 중 보고서 찾기에 쓴다. */
    List<Report> findByCanvasIdOrderByIdDesc(Long canvasId);

    /**
     * 이 캔버스의 보고서 생성 시작을 한 줄로 세우는 트랜잭션 잠금(PostgreSQL advisory lock). 트랜잭션이 끝나면 풀린다.
     * 같은 요청이 동시에 와도 진행 중 보고서가 둘 생기지 않게 한다(애널리스트 Agent V5와 같은 방식).
     */
    @Query(value = "select 1 from pg_advisory_xact_lock(hashtext('report_start:' || cast(:canvasId as text)))",
            nativeQuery = true)
    Integer lockStart(@Param("canvasId") Long canvasId);
}
