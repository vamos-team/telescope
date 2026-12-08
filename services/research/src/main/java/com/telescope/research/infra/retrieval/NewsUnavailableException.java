package com.telescope.research.infra.retrieval;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;

/**
 * 조회한 판에 뉴스가 없다(retrieval {@code NEWS_UNAVAILABLE}, #322 적재 전 판). 기사 열기에서는 없는 기사와 같이
 * {@code C002}로 나가고, 목록은 이 예외를 잡아 빈 결과로 돌려준다(#611). 다른 판으로 대신 찾지 않는다.
 */
public class NewsUnavailableException extends BusinessException {

    public NewsUnavailableException() {
        super(ErrorCode.RESOURCE_NOT_FOUND);
    }
}
