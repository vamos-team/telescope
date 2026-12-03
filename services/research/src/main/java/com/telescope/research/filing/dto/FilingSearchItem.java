package com.telescope.research.filing.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

import java.math.BigDecimal;
import java.util.List;

/** 표 검색 목록 항목. hits의 행 번호는 원본 표의 행 번호다. */
@JsonIgnoreProperties(ignoreUnknown = true)
public record FilingSearchItem(String tableId, String company, String title, String basis, String period,
                               String unit, BigDecimal score, List<Hit> hits) {
    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Hit(Integer r, String label, String grp, String why) {
    }
}
