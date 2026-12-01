package com.telescope.research.prediction.repository;

import com.telescope.research.prediction.entity.PredictionRun;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;

public interface PredictionRunRepository extends JpaRepository<PredictionRun, Long> {

    Optional<PredictionRun> findByJobId(Long jobId);

    /** 분석의 질문 생성 실행을 최근 것부터. */
    List<PredictionRun> findByAnalysisRunIdOrderByIdDesc(Long analysisRunId);
}
