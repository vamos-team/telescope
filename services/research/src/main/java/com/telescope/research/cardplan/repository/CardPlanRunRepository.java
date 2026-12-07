package com.telescope.research.cardplan.repository;

import com.telescope.research.cardplan.entity.CardPlanRun;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;

/** 카드 구성 실행 저장소(#527). */
public interface CardPlanRunRepository extends JpaRepository<CardPlanRun, Long> {

    /** 작업에 연결된 실행. 결과 저장과 작업 조회 권한에 쓴다. */
    Optional<CardPlanRun> findByJobId(Long jobId);

    /** 캔버스의 실행을 최근 것부터. */
    List<CardPlanRun> findByCanvasIdOrderByIdDesc(Long canvasId);
}
