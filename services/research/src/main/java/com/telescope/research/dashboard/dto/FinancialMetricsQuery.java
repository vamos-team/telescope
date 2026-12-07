package com.telescope.research.dashboard.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/**
 * 계정별·분기별 재무 수치 공개 조회의 쿼리(#540). 대시보드 쿼리({@link DashboardQuery})와 같은 규칙이지만,
 * 클라이언트가 고른 것만 받도록 회사·계정을 필수로 둔다(빠지면 {@code 400 C001}).
 *
 * @param companies 쉼표로 나눈 회사(예: {@code SKT,KT}). 1개 이상
 * @param metrics   쉼표로 나눈 계정 키(예: {@code rev,op}). 1개 이상. 쓸 수 있는 키는 {@code GET /api/v1/financials/metrics/keys}
 * @param from      시작 기간(연간 {@code 2021}, 분기 {@code 2025Q1}). 없으면 처음부터
 * @param to        끝 기간. 없으면 끝까지
 */
public record FinancialMetricsQuery(
        @NotBlank @Size(max = 500) String companies,
        @NotBlank @Size(max = 1000) String metrics,
        @Pattern(regexp = "[0-9]{4}(Q[1-4])?") String from,
        @Pattern(regexp = "[0-9]{4}(Q[1-4])?") String to
) {
    /** 대시보드 쿼리로 바꾼다. 회사·계정이 있으므로 retrieval에 그대로 넘기는 경로를 탄다. */
    public DashboardQuery toDashboardQuery() {
        return new DashboardQuery(companies, metrics, from, to);
    }
}
