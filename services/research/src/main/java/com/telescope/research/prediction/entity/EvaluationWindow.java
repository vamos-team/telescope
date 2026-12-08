package com.telescope.research.prediction.entity;

import java.time.LocalDate;
import java.time.YearMonth;
import java.util.Objects;
import java.util.Optional;

/**
 * 예측 평가의 평가 분기와 기간(#289, docs/ai/agent-evaluation.md 2.2). 계산은 여기서만 한다.
 *
 * <ul>
 *   <li>평가 분기 = 캔버스 분기의 다음 분기. 캔버스 분기는 바탕 분석의 기준 시점(분기 말일, C2)으로 안다</li>
 *   <li>기간 = 평가 분기가 끝난 다음 날부터 한 분기. 평가 분기의 실적 프리뷰·리뷰가 이 안에 나온다</li>
 *   <li>평가 기준 시점 = min(기간 끝, 오늘). 오늘이 평가 분기 말일 이하면 기간이 시작되지 않아 평가하지 않는다</li>
 * </ul>
 * 리포트 발행일은 {@code from ≤ 발행일 ≤ asOfDate}만 쓰고, 비어도 기간을 넓히지 않는다(루트 AGENTS.md 4장).
 *
 * @param quarter  평가 분기 {@code YYYYQn}
 * @param from     기간 시작. 늘 예측 기준 시점보다 뒤다
 * @param to       기간 끝
 * @param asOfDate 평가 기준 시점
 */
public record EvaluationWindow(String quarter, LocalDate from, LocalDate to, LocalDate asOfDate) {

    public EvaluationWindow {
        Objects.requireNonNull(quarter);
        Objects.requireNonNull(from);
        Objects.requireNonNull(to);
        Objects.requireNonNull(asOfDate);
    }

    /**
     * 예측 기준 시점(캔버스 분기 말일)과 오늘로 평가 기간을 정한다.
     *
     * @return 기간이 아직 시작되지 않았으면(오늘 ≤ 평가 분기 말일) 비어 있다
     */
    public static Optional<EvaluationWindow> of(LocalDate predictionAsOfDate, LocalDate today) {
        YearMonth evaluationQuarterEnd = YearMonth.from(predictionAsOfDate).plusMonths(3);
        LocalDate from = evaluationQuarterEnd.atEndOfMonth().plusDays(1);
        if (today.isBefore(from)) {
            return Optional.empty();
        }
        LocalDate to = YearMonth.from(from).plusMonths(2).atEndOfMonth();
        String quarter = evaluationQuarterEnd.getYear() + "Q" + ((evaluationQuarterEnd.getMonthValue() - 1) / 3 + 1);
        return Optional.of(new EvaluationWindow(quarter, from, to, today.isBefore(to) ? today : to));
    }
}
