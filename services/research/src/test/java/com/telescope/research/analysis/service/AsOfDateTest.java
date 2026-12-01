package com.telescope.research.analysis.service;

import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;

import java.time.LocalDate;

import static org.assertj.core.api.Assertions.assertThat;

class AsOfDateTest {

    @ParameterizedTest
    @CsvSource({
            "2026년 1분기, 2026-03-31",
            "2026년 2분기, 2026-06-30",
            "2026년 3분기, 2026-09-30",
            "2025년 4분기, 2025-12-31",
    })
    void 분기의_마지막_날이_기준_시점이다(String quarter, LocalDate expected) {
        assertThat(AsOfDate.fromQuarter(quarter)).contains(expected);
    }

    @ParameterizedTest
    @ValueSource(strings = {"2026Q1", "2026년 5분기", "2026년1분기", "", "1분기"})
    void 형식이_다르면_비어_있다(String quarter) {
        assertThat(AsOfDate.fromQuarter(quarter)).isEmpty();
    }
}
