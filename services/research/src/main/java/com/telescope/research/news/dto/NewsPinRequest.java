package com.telescope.research.news.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;

import java.util.Map;

/**
 * 기사 고르기 요청(#686, api-spec.md 7.3).
 *
 * @param company 회사({@code SKT}·{@code KT}·{@code LGU+}·{@code SKB})
 * @param query   그 기사를 찾은 검색어(기록용). 앞뒤 공백을 뺀 뒤 100자 이하인지는 서비스가 검색과 같은 기준으로 본다
 * @param item    실시간 검색이 준 그 카드의 {@code item}(네이버 원본 항목) 그대로
 */
public record NewsPinRequest(
        @NotBlank String company,
        String query,
        @NotNull @NotEmpty Map<String, Object> item
) {
}
