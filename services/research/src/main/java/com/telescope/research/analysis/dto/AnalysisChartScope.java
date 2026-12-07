package com.telescope.research.analysis.dto;

import java.time.LocalDate;

/**
 * 분석 당시 차트(#482)를 그릴 범위. 분석을 시작할 때 고정한 값이다.
 *
 * @param dataVersionId 분석에 쓴 재무 자료 판. 판 없이 실행된 분석이면 {@code null}
 * @param asOfDate      분석의 기준 시점
 */
public record AnalysisChartScope(Long dataVersionId, LocalDate asOfDate) {
}
