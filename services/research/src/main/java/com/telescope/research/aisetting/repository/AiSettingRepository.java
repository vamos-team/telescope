package com.telescope.research.aisetting.repository;

import com.telescope.research.aisetting.entity.AiSetting;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

import java.util.List;
import java.util.Optional;

public interface AiSettingRepository extends JpaRepository<AiSetting, Long> {

    /** 지금 설정(가장 최근 버전). 한 번도 저장하지 않았으면 비어 있다. */
    Optional<AiSetting> findTopByOrderByIdDesc();

    /** 최근 버전부터 100개(이력 화면). */
    List<AiSetting> findTop100ByOrderByIdDesc();

    /**
     * 설정 저장·끄기를 한 줄로 세우는 트랜잭션 잠금(PostgreSQL advisory lock). 트랜잭션이 끝나면 풀린다.
     * 모델 변경과 끄기(키 폐기)가 겹쳐 최신 설정이 폐기된 키를 가리키지 않게 한다(#999 리뷰).
     */
    @Query(value = "select 1 from pg_advisory_xact_lock(hashtext('ai_setting'))", nativeQuery = true)
    Integer lock();
}
