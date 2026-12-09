package com.telescope.research.news.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

import java.util.Map;

/**
 * 기사 고르기 요청(#686, api-spec.md 7.3).
 *
 * @param company 회사({@code SKT}·{@code KT}·{@code LGU+}·{@code SKB})
 * @param query   그 기사를 찾은 검색어(기록용, 100자 이하)
 * @param item    실시간 검색이 준 그 카드의 {@code item}(네이버 원본 항목) 그대로
 */
public record NewsPinRequest(
        @NotBlank String company,
        @Size(max = 100) String query,
        @NotNull @NotEmpty Map<String, Object> item
) {
}
