package com.telescope.research.infra.retrieval;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;

/** 요청 시작 때 선택한 활성 판의 불변 복사본. 파일 위치는 화면 입력으로 받지 않는다. */
public record RetrievalVersion(Long id, String duckdbPath) {
    public RetrievalVersion {
        if (id == null || id <= 0 || duckdbPath == null || duckdbPath.isBlank()) {
            throw new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
        }
    }
}
