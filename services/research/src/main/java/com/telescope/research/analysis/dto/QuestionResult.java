package com.telescope.research.analysis.dto;

import java.util.List;
import java.util.Map;

/**
 * 분석 하나 조회에 붙일 질문 생성 결과(질문 기능이 분석 기능에 넘기는 값).
 *
 * @param latestRun   가장 최근 실행(진행 중·실패 포함). 실행이 없으면 {@code null}
 * @param questions   가장 최근에 성공한 실행의 질문. 성공한 실행이 없으면 {@code null}, 성공했는데 0개면 빈 목록
 * @param assumptions 같은 실행의 가정. 규칙은 {@code questions}와 같다
 */
public record QuestionResult(
        QuestionRunView latestRun,
        List<Map<String, Object>> questions,
        List<Map<String, Object>> assumptions
) {
    /** 질문을 만든 적이 없는 분석. */
    public static final QuestionResult NONE = new QuestionResult(null, null, null);
}
