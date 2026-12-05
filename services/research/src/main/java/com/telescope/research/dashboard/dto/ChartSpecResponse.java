package com.telescope.research.dashboard.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.telescope.research.infra.retrieval.dto.DatasetResponse;

import java.math.BigDecimal;
import java.util.List;

/**
 * retrieval이 만든 ChartSpec v1(camelCase). 숫자·계열 이름·근거는 바꾸지 않고 전달한다.
 * 판 번호는 다른 화면 응답처럼 {@code dataset.dataVersionId}에 있다.
 */
@JsonIgnoreProperties(ignoreUnknown = true)
public record ChartSpecResponse(Integer specVersion, String kind, String chartType, String title, String subtitle,
                                List<String> companies, String basis, String period, String unit, String unitLabel,
                                String asOfDate, List<String> labels, List<Series> series,
                                List<ReferenceLine> referenceLines, Integer missingCount, DatasetResponse dataset) {
    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Series(String name, String company, String format, String mark, String axis, boolean highlight,
                         List<Point> points) {
    }

    /** 값이 없으면 {@code value}가 null이다. 0으로 채우지 않는다. */
    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Point(BigDecimal value, List<String> cites, String publishedDate, boolean citesComplete) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record ReferenceLine(BigDecimal value, String label, String axis) {
    }
}
