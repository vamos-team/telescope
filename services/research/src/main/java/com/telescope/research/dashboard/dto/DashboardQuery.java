package com.telescope.research.dashboard.dto;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

import java.util.Arrays;
import java.util.List;

/** 연간 범위는 해당 연도의 분기와 연간 값을 모두 포함한다(retrieval의 기간 계약). */
public record DashboardQuery(
        @Size(max = 500) String companies,
        @Size(max = 1000) String metrics,
        @Pattern(regexp = "[0-9]{4}(Q[1-4])?") String from,
        @Pattern(regexp = "[0-9]{4}(Q[1-4])?") String to
) {
    /** 고른 회사. 요청에 없으면 {@code defaults}(서버가 정한 기본 회사, 켜진 상장사 #899)를 쓴다. */
    public List<String> companyList(List<String> defaults) {
        return companies == null ? defaults : csv(companies);
    }

    public List<String> metricList() {
        return metrics == null ? null : csv(metrics);
    }

    public void validateRange() {
        if ((from != null && !from.matches("[0-9]{4}(Q[1-4])?"))
                || (to != null && !to.matches("[0-9]{4}(Q[1-4])?"))
                || (from != null && to != null && bound(from, true) > bound(to, false))) {
            throw new BusinessException(ErrorCode.INVALID_INPUT);
        }
    }

    /** 기간(연간 {@code 2025}, 분기 {@code 2025Q1})이 요청한 범위 안인지. retrieval의 범위 규칙과 같다. */
    public boolean contains(String period) {
        // 연간 값은 그해 4분기 뒤에 둔다
        int key = period.length() == 4 ? bound(period, true) + 5 : bound(period, true);
        return (from == null || bound(from, true) <= key) && (to == null || key <= bound(to, false));
    }

    private static int bound(String period, boolean low) {
        return Integer.parseInt(period.substring(0, 4)) * 10
                + (period.length() == 4 ? (low ? 0 : 9) : period.charAt(5) - '0');
    }

    private static List<String> csv(String value) {
        List<String> entries = Arrays.stream(value.split(",", -1)).map(String::strip).distinct().toList();
        if (entries.stream().anyMatch(String::isEmpty)) {
            throw new BusinessException(ErrorCode.INVALID_INPUT);
        }
        return entries;
    }
}
