package com.telescope.research.analysis.repository;

import com.telescope.research.analysis.entity.AnalysisRun;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;

public interface AnalysisRunRepository extends JpaRepository<AnalysisRun, Long> {

    Optional<AnalysisRun> findByJobId(Long jobId);

    /** 캔버스의 분석 실행을 최근 것부터. */
    List<AnalysisRun> findByCanvasIdOrderByIdDesc(Long canvasId);
}
