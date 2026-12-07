package com.telescope.research.claim.repository;

import com.telescope.research.claim.entity.ClaimRun;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;

public interface ClaimRunRepository extends JpaRepository<ClaimRun, Long> {

    /** 작업에 연결된 실행. 결과 저장과 작업 조회 권한에 쓴다. */
    Optional<ClaimRun> findByJobId(Long jobId);

    /** 캔버스의 실행을 최근 것부터. */
    List<ClaimRun> findByCanvasIdOrderByIdDesc(Long canvasId);
}
