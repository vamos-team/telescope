package com.telescope.research.aisetting.repository;

import com.telescope.research.aisetting.entity.AiSetting;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;

public interface AiSettingRepository extends JpaRepository<AiSetting, Long> {

    /** 지금 설정(가장 최근 버전). 한 번도 저장하지 않았으면 비어 있다. */
    Optional<AiSetting> findTopByOrderByIdDesc();

    /** 최근 버전부터 100개(이력 화면). */
    List<AiSetting> findTop100ByOrderByIdDesc();
}
