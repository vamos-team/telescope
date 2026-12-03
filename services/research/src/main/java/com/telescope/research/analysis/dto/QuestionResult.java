package com.telescope.research.analysis.dto;

import java.util.List;
import java.util.Map;

/**
 * 분석 하나 조회에 붙일 질문 생성 결과(질문 기능이 분석 기능에 넘기는 값). 가장 최근에 성공한 실행의 것이다.
 * 진행 중·실패한 실행은 싣지 않는다(화면은 작업 폴링으로 본다, #219 댓글 7).
 *
 * @param report        애널리스트 리포트 본문 {@code { title, summary, sections[] }}(#332). 성공한 실행이 없거나 리포트가 없는
 *                      이전 결과면 {@code null}
 * @param questions     질문. 성공한 실행이 없으면 {@code null}, 성공했는데 0개면 빈 목록
 * @param assumptions   가정. 규칙은 {@code questions}와 같다
 * @param missingInputs 질문을 만들 때 빠진 입력({@code meta.signals.missingInputs}). 성공한 실행이 없거나 빠진 입력이
 *                      없으면 {@code null}(화면은 배열이 오면 안내 줄을 그린다)
 */
public record QuestionResult(
        Map<String, Object> report,
        List<Map<String, Object>> questions,
        List<Map<String, Object>> assumptions,
        List<String> missingInputs
) {
    /** 질문을 만든 적이 없거나 성공한 실행이 없는 분석. */
    public static final QuestionResult NONE = new QuestionResult(null, null, null, null);
}
