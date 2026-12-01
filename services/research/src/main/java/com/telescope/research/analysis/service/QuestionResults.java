package com.telescope.research.analysis.service;

import com.telescope.research.analysis.dto.QuestionResult;

/**
 * 분석 하나 조회에 질문 생성 결과를 붙이기 위한 조회 창구. 질문 기능(prediction)이 구현한다.
 * 질문 기능이 분석 기능({@link AnalysisService})을 쓰므로, 분석 쪽은 이 인터페이스에만 기대 서로 부르지 않게 한다.
 */
public interface QuestionResults {

    /** 분석의 질문 생성 결과. 만든 적이 없으면 {@link QuestionResult#NONE}. 권한 확인은 부르는 쪽이 한다. */
    QuestionResult of(Long analysisId);
}
