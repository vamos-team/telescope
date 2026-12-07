package com.telescope.research.infra.retrieval;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;

/**
 * retrieval이 판 파일을 저장소에서 찾지 못했다({@code DATA_VERSION_NOT_FOUND}). 화면에는 다른 조회 장애처럼 {@code F002}로 나간다.
 * 분석 당시 판처럼 다시 시도해도 열 수 없는 판을 부른 쪽은 이 예외로 구분해 {@code F003}으로 바꾼다(#482).
 */
public class RetrievalVersionNotFoundException extends BusinessException {

    public RetrievalVersionNotFoundException() {
        super(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }
}
