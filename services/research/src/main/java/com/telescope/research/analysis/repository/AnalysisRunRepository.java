package com.telescope.research.analysis.repository;

import com.telescope.research.analysis.entity.AnalysisRun;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.List;
import java.util.Optional;

public interface AnalysisRunRepository extends JpaRepository<AnalysisRun, Long> {

    Optional<AnalysisRun> findByJobId(Long jobId);

    /** 캔버스의 분석 목록을 최근 것부터, 목록에 필요한 컬럼만 읽는다(캔버스 상태·결과 JSON은 읽지 않는다). */
    @Query("""
            select new com.telescope.research.analysis.repository.AnalysisRunSummary(
                r.id, r.jobId, r.asOfDate, r.userInput, r.requestedBy, r.canvasLastSeq, r.createdAt)
            from AnalysisRun r
            where r.canvasId = :canvasId
            order by r.id desc
            """)
    List<AnalysisRunSummary> findSummariesByCanvasId(@Param("canvasId") Long canvasId);
}
