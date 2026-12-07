package com.telescope.research.analysis.service;

import java.time.LocalDate;
import java.time.YearMonth;
import java.util.Optional;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 캔버스 분기에서 기준 시점을 계산하는 유일한 곳(ai-contract 2.14 C2, analysis.md A12).
 * 기준 시점은 그 분기의 마지막 날이다. 예: "2026년 1분기" → 2026-03-31.
 * C2가 바뀌면 여기만 고친다.
 */
public final class AsOfDate {

    /** canvas가 보장하는 분기 형식(canvas.md 12장 S4). */
    private static final Pattern QUARTER = Pattern.compile("^(\\d{4})년 ([1-4])분기$");

    private AsOfDate() {
    }

    /** 분기의 마지막 날. 형식이 다르면 비어 있다. */
    public static Optional<LocalDate> fromQuarter(String quarter) {
        if (quarter == null) {
            return Optional.empty();
        }
        Matcher m = QUARTER.matcher(quarter.strip());
        if (!m.matches()) {
            return Optional.empty();
        }
        int year = Integer.parseInt(m.group(1));
        int lastMonth = Integer.parseInt(m.group(2)) * 3;
        return Optional.of(YearMonth.of(year, lastMonth).atEndOfMonth());
    }
}
