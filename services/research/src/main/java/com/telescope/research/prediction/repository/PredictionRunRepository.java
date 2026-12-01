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

    /**
     * 이 분석의 질문 생성 시작을 한 줄로 세우는 트랜잭션 잠금(PostgreSQL advisory lock). 트랜잭션이 끝나면 풀린다.
     * 같은 분석에 동시에 온 시작 요청이 둘 다 새 실행을 만들지 않게 한다(analysis.md A26).
     */
    @Query(value = "select 1 from pg_advisory_xact_lock(hashtext('prediction_start:' || cast(:analysisRunId as text)))",
            nativeQuery = true)
    Integer lockStart(@Param("analysisRunId") Long analysisRunId);
}
