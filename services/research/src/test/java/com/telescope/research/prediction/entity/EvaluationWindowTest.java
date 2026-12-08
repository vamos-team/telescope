package com.telescope.research.prediction.entity;

import org.junit.jupiter.api.Test;

import java.time.LocalDate;

import static org.assertj.core.api.Assertions.assertThat;

/** 평가 분기·기간·기준 시점 계산(docs/ai/agent-evaluation.md 2.2). */
class EvaluationWindowTest {

    private static final LocalDate Q1_26 = LocalDate.of(2026, 3, 31);

    @Test
    void 캔버스_분기의_다음_분기가_평가_분기이고_기간은_그_분기가_끝난_다음_날부터_한_분기다() {
        assertThat(EvaluationWindow.of(Q1_26, LocalDate.of(2026, 12, 8))).contains(new EvaluationWindow(
                "2026Q2", LocalDate.of(2026, 7, 1), LocalDate.of(2026, 9, 30), LocalDate.of(2026, 9, 30)));
    }

    @Test
    void 연말_분기는_다음_해_1분기로_넘어간다() {
        assertThat(EvaluationWindow.of(LocalDate.of(2025, 12, 31), LocalDate.of(2026, 12, 8))).contains(
                new EvaluationWindow("2026Q1", LocalDate.of(2026, 4, 1), LocalDate.of(2026, 6, 30),
                        LocalDate.of(2026, 6, 30)));
        assertThat(EvaluationWindow.of(LocalDate.of(2026, 9, 30), LocalDate.of(2027, 2, 1))).contains(
                new EvaluationWindow("2026Q4", LocalDate.of(2027, 1, 1), LocalDate.of(2027, 3, 31),
                        LocalDate.of(2027, 2, 1)));
    }

    @Test
    void 기간_중이면_기준_시점은_오늘이다() {
        assertThat(EvaluationWindow.of(Q1_26, LocalDate.of(2026, 8, 14)))
                .map(EvaluationWindow::asOfDate).contains(LocalDate.of(2026, 8, 14));
        assertThat(EvaluationWindow.of(Q1_26, LocalDate.of(2026, 7, 1)))
                .map(EvaluationWindow::asOfDate).contains(LocalDate.of(2026, 7, 1));
    }

    @Test
    void 평가_분기_말일까지는_기간이_시작되지_않아_비어_있다() {
        assertThat(EvaluationWindow.of(Q1_26, LocalDate.of(2026, 6, 30))).isEmpty();
        assertThat(EvaluationWindow.of(Q1_26, LocalDate.of(2026, 4, 15))).isEmpty();
    }
}
