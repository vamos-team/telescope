package com.telescope.research.datasync.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class DataSyncJobAccessPolicyTest {

    DataSyncJobAccessPolicy policy = new DataSyncJobAccessPolicy();

    @Test
    void 관리자만_적재_작업을_본다() {
        assertThatCode(() -> policy.requireView(3L, 1L, true)).doesNotThrowAnyException();
        assertThatThrownBy(() -> policy.requireView(3L, 7L, false))
                .isInstanceOf(BusinessException.class)
                .extracting(e -> ((BusinessException) e).getErrorCode()).isEqualTo(ErrorCode.ACCESS_DENIED);
    }
}
