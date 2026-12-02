package com.telescope.research.filing.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonInclude;
import com.telescope.research.infra.retrieval.dto.DatasetResponse;

import java.math.BigDecimal;
import java.util.List;

/** retrieval이 읽은 원본 표. 값·단위·행 번호를 변환하지 않는다. */
@JsonIgnoreProperties(ignoreUnknown = true)
public record FilingTableResponse(
        String tableId, String rceptNo, String company, String corpCode, String title, String noteNo,
        String rceptDate, String reportCode, String basis, String period, String unit,
        List<String> caption, List<String> cols, List<ColumnPeriod> colPeriods, List<Row> rows,
        Integer headerRows, Integer labelCols, List<List<List<Object>>> raw,
        DatasetResponse dataset, String supersededBy
) {
    @JsonIgnoreProperties(ignoreUnknown = true)
    public record ColumnPeriod(String type, String start, String end) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Row(Integer r, String label, String path, String grp, Integer depth, List<String> notes,
                      List<BigDecimal> values, List<String> acodes, String conceptId, String stdConceptId,
                      @JsonInclude(JsonInclude.Include.NON_NULL) String rowKey,
                      @JsonInclude(JsonInclude.Include.NON_NULL) Boolean negated) {
    }
}
