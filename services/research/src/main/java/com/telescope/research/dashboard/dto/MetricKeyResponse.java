package com.telescope.research.dashboard.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

import java.util.List;

/**
 * 재무 수치 조회에 쓸 수 있는 계정 키 하나(#540). retrieval 계정 사전({@code METRICS})을 그대로 전달한다.
 *
 * @param id          계정 키(예: {@code rev}). {@code metrics} 쿼리에 쓴다
 * @param name        이름(예: 매출(영업수익))
 * @param kind        {@code flow}(기간 값) · {@code stock}(잔액) · {@code member}(차원 값) · {@code none}(XBRL에 없어 값이 오지 않음)
 * @param quarterly   분기 값도 오는지(아니면 연간만)
 * @param separateFor 별도 기준 값도 오는 회사
 */
@JsonIgnoreProperties(ignoreUnknown = true)
public record MetricKeyResponse(String id, String name, String kind, boolean quarterly, List<String> separateFor) {
}
