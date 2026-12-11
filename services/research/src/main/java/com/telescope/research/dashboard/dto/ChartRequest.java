package com.telescope.research.dashboard.dto;

import com.fasterxml.jackson.annotation.JsonIgnore;
import jakarta.validation.constraints.AssertTrue;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;

/**
 * 회사 재무 차트 요청(ChartSpec v1 프리셋, docs/ai/visualization.md 4·5장). 빈 값은 화면 기본값으로 채워 보낸다.
 * 화면은 판·기준 시점을 보내지 않는다(filing.md 호출 계약).
 *
 * @param company    회사 짧은 이름. 여기서는 형식만 보고, 받는 회사는 서비스가 회사 표(상장사)로 확인한다(#922)
 * @param kind       차트 프리셋. retrieval 목록과 같다. {@code yoy_heat}(주요 지표 전년 대비 증감, #683)은 지표 타일과 같은
 *                   표 모양({@code chartType: kpis})으로 온다
 * @param analysisId 검토 근거를 열 때 근거가 나온 분석(#482). 있으면 서버가 그 분석의 판·기준 시점으로 그린다.
 *                   없으면 활성 판, 기준 시점 없음(둘러보기)
 */
public record ChartRequest(
        @NotNull @Pattern(regexp = "kpis|perf_combo|margin_lines|growth_rev_op|stab_ratios|bs_le|cf_act|capex_combo|peer_opm|yoy_heat")
        String kind,
        @Size(min = 1, max = 20) String company,
        @Pattern(regexp = "y|q") String period,
        @Pattern(regexp = "consolidated|separate") String basis,
        @Pattern(regexp = "eok|bil|tril") String unit,
        @Positive Long analysisId
) {
    public ChartRequest {
        period = orDefault(period, "y");
        basis = orDefault(basis, "consolidated");
        unit = orDefault(unit, "eok");
    }

    /** 둘러보기 요청(분석 없음). 활성 판으로 그린다. */
    public ChartRequest(String kind, String company, String period, String basis, String unit) {
        this(kind, company, period, basis, unit, null);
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
