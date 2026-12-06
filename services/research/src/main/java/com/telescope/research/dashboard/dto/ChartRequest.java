package com.telescope.research.dashboard.dto;

import com.fasterxml.jackson.annotation.JsonIgnore;
import jakarta.validation.constraints.AssertTrue;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;

/**
 * 회사 재무 차트 요청(ChartSpec v1 프리셋, docs/ai/visualization.md 4·5장). 빈 값은 화면 기본값으로 채워 보낸다.
 * 기준 시점은 받지 않는다. 화면용 공용 조회는 기준 시점을 보내지 않는다(filing.md 호출 계약).
 */
public record ChartRequest(
        @NotNull @Pattern(regexp = "kpis|perf_combo|margin_lines|growth_rev_op|stab_ratios|bs_le|cf_act|capex_combo|peer_opm")
        String kind,
        @Pattern(regexp = "SKT|KT|LGU\\+") String company,
        @Pattern(regexp = "y|q") String period,
        @Pattern(regexp = "consolidated|separate") String basis,
        @Pattern(regexp = "eok|bil|tril") String unit
) {
    public ChartRequest {
        period = orDefault(period, "y");
        basis = orDefault(basis, "consolidated");
        unit = orDefault(unit, "eok");
    }

    private static String orDefault(String value, String fallback) {
        return value == null || value.isEmpty() ? fallback : value;
    }

    /** 동종사 순위 말고는 회사가 있어야 한다. 다른 회사로 대신 그리지 않는다. */
    @JsonIgnore
    @AssertTrue
    public boolean isCompanyGiven() {
        return company != null || "peer_opm".equals(kind);
    }
}
