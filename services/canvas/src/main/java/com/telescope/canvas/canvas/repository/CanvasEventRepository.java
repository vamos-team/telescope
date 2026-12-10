package com.telescope.canvas.canvas.repository;

import com.telescope.canvas.canvas.entity.CanvasEvent;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.Collection;
import java.util.List;

public interface CanvasEventRepository extends JpaRepository<CanvasEvent, Long> {

    /**
     * 활동 로그용: 주어진 종류의 이벤트를 최근 순으로 {@code limit}건. 도장 조작으로 표시된 이벤트(payload {@code "stamp": true},
     * #773)는 뺀다. 도장 찍기({@code add_stamp})는 종류에서 이미 빠져 있다.
     * 스키마는 {@code {h-schema}}로 붙인다(네이티브 쿼리에는 {@code hibernate.default_schema}가 자동으로 붙지 않는다).
     */
    @Query(value = """
            select * from {h-schema}canvas_event
            where canvas_id = :canvasId and type in (:types)
              and (payload ->> 'stamp') is distinct from 'true'
            order by seq desc
            limit :limit""", nativeQuery = true)
    List<CanvasEvent> findActivities(@Param("canvasId") Long canvasId, @Param("types") Collection<String> types,
                                     @Param("limit") int limit);

    /** 이 캔버스의 이벤트 전체(번호 순). 테스트와 복구 확인에 쓴다. */
    List<CanvasEvent> findByCanvasIdOrderBySeqAsc(Long canvasId);
}
