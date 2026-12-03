package com.telescope.research.dashboard.service;

import com.telescope.common.exception.ErrorCode;
import com.telescope.research.dashboard.dto.DashboardQuery;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.infra.retrieval.RetrievalClient;
import com.telescope.research.infra.retrieval.RetrievalVersion;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.*;

class DashboardServiceTest {
    private final DataSyncService dataSync = mock(DataSyncService.class);
    private final RetrievalClient retrieval = mock(RetrievalClient.class);
    private final DashboardService service = new DashboardService(dataSync, retrieval);

    @Test
    void 연간_기간_안의_분기는_유효하고_동일_판으로_요청한다() {
        DataVersion version = mock(DataVersion.class);
        when(version.getId()).thenReturn(3L);
        when(version.getFilePath()).thenReturn("duckdb/3.duckdb");
        when(dataSync.activeVersion()).thenReturn(Optional.of(version));
        service.get(new DashboardQuery(null, "rev", "2025", "2025Q1"));
        verify(retrieval).metrics(new RetrievalVersion(3L, "duckdb/3.duckdb"), List.of("SKT", "KT", "LGU+"),
                List.of("rev"), "2025", "2025Q1");
        verify(dataSync, times(1)).activeVersion();
    }

    @Test
    void 역전된_기간은_활성판을_읽기_전에_거절한다() {
        assertThatThrownBy(() -> service.get(new DashboardQuery(null, null, "2026Q1", "2025")))
                .extracting("errorCode").isEqualTo(ErrorCode.INVALID_INPUT);
        verifyNoInteractions(dataSync, retrieval);
    }
}
