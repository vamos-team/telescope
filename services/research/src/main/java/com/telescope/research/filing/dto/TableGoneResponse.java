package com.telescope.research.filing.dto;

/** 410 응답의 data. 정정본에 조회할 수 있는 같은 표가 없으면 supersededBy는 null이다. */
public record TableGoneResponse(String tableId, String supersededBy) {
}
