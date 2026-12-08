package com.telescope.research.analysis.service;

import java.util.Map;

/**
 * 분석 하나 조회에 예측 평가 결과를 붙이기 위한 조회 창구(#289). 질문 기능(prediction)이 구현한다.
 * {@link QuestionResults}와 같은 이유로, 분석 쪽은 이 인터페이스에만 기대 서로 부르지 않게 한다(A23).
 */
public interface EvaluationResults {

    /**
     * 분석의 가장 최근 성공한 평가 결과에 {@code evaluatedAt}(작업이 끝난 시각)을 더한 것. 평가한 적이 없거나 성공한 평가가
     * 없으면 {@code null}. 권한 확인은 부르는 쪽이 한다.
     */
    Map<String, Object> of(Long analysisId);
}
