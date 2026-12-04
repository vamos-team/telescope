package com.telescope.research.filing.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.telescope.research.infra.retrieval.dto.DatasetResponse;

import java.util.List;
import java.util.regex.Pattern;

/**
 * 공시 원문·IR 자료에서 읽은 표(#436). 숫자를 검산하지 않아 글자 그대로만 준다. 계산과 비교에 쓰지 않는다.
 *
 * @param origin 읽은 방법. {@code code}(문서의 표를 코드로 읽음) 또는 {@code vlm}(그림을 모델이 읽음)
 * @param rows   행마다 칸의 글자
 */
@JsonIgnoreProperties(ignoreUnknown = true)
public record FilingDocumentTable(String tableId, String title, String unit, String origin, List<List<String>> rows,
                                  DatasetResponse dataset) {
    private static final Pattern TABLE_ID = Pattern.compile("[A-Za-z0-9._:-]{1,200}#[tv][A-Za-z0-9._-]{1,80}");

    /** 원문 표 번호 형식({@code dart:접수번호#t12})이 맞는지. */
    public static boolean isTableId(String value) {
        return value != null && TABLE_ID.matcher(value).matches();
    }
}
