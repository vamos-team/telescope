package com.telescope.research.document.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

/**
 * 공용 문서 원문의 한 단위(#436). 공시는 절, IR은 쪽 하나다.
 *
 * @param unitId 문서 안의 번호({@code s12}, {@code p3})
 * @param title  제목
 * @param page   쪽 번호. 공시는 {@code null}
 */
@JsonIgnoreProperties(ignoreUnknown = true)
public record DocumentUnit(String unitId, String title, Integer page) {
}
