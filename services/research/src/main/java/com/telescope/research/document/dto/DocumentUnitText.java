package com.telescope.research.document.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

import java.util.List;

/**
 * 원문 한 단위의 본문(#436).
 *
 * @param text     본문. 표 자리에는 표 번호와 제목만 있다
 * @param tableIds 본문에 나오는 표 번호. 공시 표와 원문 표가 섞여 있을 수 있다
 */
@JsonIgnoreProperties(ignoreUnknown = true)
public record DocumentUnitText(String unitId, String title, Integer page, String text, List<String> tableIds) {
}
