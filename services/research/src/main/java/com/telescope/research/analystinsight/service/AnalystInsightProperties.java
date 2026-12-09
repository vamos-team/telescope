package com.telescope.research.analystinsight.service;

import org.springframework.boot.context.properties.ConfigurationProperties;

import java.util.List;

/**
 * 둘러보기 연간 애널리스트 Agent 설정(#669, {@code app.analyst-insight}).
 *
 * @param years        만들 연도. 비우면 올해 직전 5개 연도(둘러보기 연간 축과 같음, 예: 2026년이면 2021~2025)
 * @param autoGenerate 새 판이 활성화되면 배치로 만들지. 기본 {@code true}
 */
@ConfigurationProperties("app.analyst-insight")
public record AnalystInsightProperties(List<Integer> years, Boolean autoGenerate) {

    /** 배치로 만들지. 값이 없으면 만든다. */
    public boolean autoGenerateEnabled() {
        return autoGenerate == null || autoGenerate;
    }
}
