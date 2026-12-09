package com.telescope.research.analystview.repository;

import com.telescope.research.analystview.entity.AnalystViewRun;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.List;
import java.util.Optional;

/** 애널리스트 Agent 실행 저장소(#657). */
public interface AnalystViewRunRepository extends JpaRepository<AnalystViewRun, Long> {

    /** 작업에 연결된 실행. 결과 저장과 작업 조회 권한에 쓴다. */
    Optional<AnalystViewRun> findByJobId(Long jobId);

    /** 캔버스의 실행을 최근 것부터. 목록과 진행 중 실행 찾기에 쓴다. */
    List<AnalystViewRun> findByCanvasIdOrderByIdDesc(Long canvasId);

    /**
     * 이 캔버스의 애널리스트 Agent 시작을 한 줄로 세우는 트랜잭션 잠금(PostgreSQL advisory lock). 트랜잭션이 끝나면 풀린다.
     * 같은 요청이 동시에 와도 진행 중 실행이 둘 생기지 않게 한다(analyst-view.md V5, 질문 생성 A26과 같은 방식).
     */
    @Query(value = "select 1 from pg_advisory_xact_lock(hashtext('analyst_view_start:' || cast(:canvasId as text)))",
            nativeQuery = true)
    Integer lockStart(@Param("canvasId") Long canvasId);
}
