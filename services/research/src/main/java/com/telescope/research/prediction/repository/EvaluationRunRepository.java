package com.telescope.research.prediction.repository;

import com.telescope.research.prediction.entity.EvaluationRun;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.List;
import java.util.Optional;

public interface EvaluationRunRepository extends JpaRepository<EvaluationRun, Long> {

    Optional<EvaluationRun> findByJobId(Long jobId);

    /** 분석의 평가 실행 번호·작업 번호를 최근 것부터. 결과 JSON은 읽지 않는다. */
    @Query("""
            select new com.telescope.research.prediction.repository.PredictionRunRef(r.id, r.jobId)
            from EvaluationRun r
            where r.analysisRunId = :analysisRunId
            order by r.id desc
            """)
    List<PredictionRunRef> findRefsByAnalysisRunId(@Param("analysisRunId") Long analysisRunId);

    /** 한 질문 생성 실행을 평가한 실행 번호·작업 번호를 최근 것부터. 결과 JSON은 읽지 않는다. */
    @Query("""
            select new com.telescope.research.prediction.repository.PredictionRunRef(r.id, r.jobId)
            from EvaluationRun r
            where r.predictionRunId = :predictionRunId
            order by r.id desc
            """)
    List<PredictionRunRef> findRefsByPredictionRunId(@Param("predictionRunId") Long predictionRunId);

    /**
     * 이 분석의 평가 시작을 한 줄로 세우는 트랜잭션 잠금(PostgreSQL advisory lock). 트랜잭션이 끝나면 풀린다.
     * 같은 분석에 동시에 온 시작 요청이 둘 다 새 실행을 만들지 않게 한다(질문 생성 A26과 같다).
     */
    @Query(value = "select 1 from pg_advisory_xact_lock(hashtext('evaluation_start:' || cast(:analysisRunId as text)))",
            nativeQuery = true)
    Integer lockStart(@Param("analysisRunId") Long analysisRunId);
}
