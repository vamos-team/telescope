package com.telescope.research.prediction.repository;

import com.telescope.research.prediction.entity.PredictionRun;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.List;
import java.util.Optional;

public interface PredictionRunRepository extends JpaRepository<PredictionRun, Long> {

    Optional<PredictionRun> findByJobId(Long jobId);

    /** 분석의 질문 생성 실행을 최근 것부터. 결과 JSON까지 모두 읽는다. */
    List<PredictionRun> findByAnalysisRunIdOrderByIdDesc(Long analysisRunId);

    /** 분석의 질문 생성 실행 번호·작업 번호를 최근 것부터. 결과 JSON은 읽지 않는다. */
    @Query("""
            select new com.telescope.research.prediction.repository.PredictionRunRef(r.id, r.jobId)
            from PredictionRun r
            where r.analysisRunId = :analysisRunId
            order by r.id desc
            """)
    List<PredictionRunRef> findRefsByAnalysisRunId(@Param("analysisRunId") Long analysisRunId);
}
