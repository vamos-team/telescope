package com.telescope.research.dashboard.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonInclude;
import com.telescope.research.infra.retrieval.dto.DatasetResponse;

import java.math.BigDecimal;
import java.util.List;

/** 지표 값·누락 사유·판 정보. 화면 표시용 비율·단위 환산은 이 응답을 받아 화면에서 계산한다. */
@JsonIgnoreProperties(ignoreUnknown = true)
public record DashboardResponse(List<Value> values, List<Missing> missing, DatasetResponse dataset) {
    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Value(String metric, String company, String basis, String period, BigDecimal value,
                        String unit, String conceptId, String tableId,
                        @JsonInclude(JsonInclude.Include.NON_NULL) String member,
                        @JsonInclude(JsonInclude.Include.NON_NULL) Derived derived) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Missing(String metric, String company, String basis, String period, String reason) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Derived(String op, String expr, List<Input> inputs) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Input(String role, String tableId, String conceptId, String period, BigDecimal value) {
    }
}
