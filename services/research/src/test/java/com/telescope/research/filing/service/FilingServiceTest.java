package com.telescope.research.filing.service;

import com.telescope.common.exception.ErrorCode;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.infra.retrieval.RetrievalClient;
import com.telescope.research.infra.retrieval.RetrievalVersion;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.*;

class FilingServiceTest {
    private final DataSyncService dataSync = mock(DataSyncService.class);
    private final RetrievalClient retrieval = mock(RetrievalClient.class);
    private final FilingService service = new FilingService(dataSync, retrieval);

    @Test
    void 다음_요청부터_새_활성판을_쓰고_한_요청_안에서는_다시_선택하지_않는다() {
        DataVersion first = version(3L, "duckdb/3.duckdb");
        DataVersion next = version(4L, "duckdb/4.duckdb");
        when(dataSync.activeVersion()).thenReturn(Optional.of(first)).thenReturn(Optional.of(next));
        when(retrieval.search(any(), anyString())).thenReturn(List.of());
        service.search(" 자산 ");
        service.search("부채");
        verify(dataSync, times(2)).activeVersion();
        verify(retrieval).search(new RetrievalVersion(3L, "duckdb/3.duckdb"), "자산");
        verify(retrieval).search(new RetrievalVersion(4L, "duckdb/4.duckdb"), "부채");
        verifyNoMoreInteractions(retrieval);
    }

    @Test
    void 활성판에_파일키가_없으면_다른_파일로_대체하지_않는다() {
        DataVersion version = version(3L, " ");
        when(dataSync.activeVersion()).thenReturn(Optional.of(version));
        assertThatThrownBy(() -> service.search("자산"))
                .extracting("errorCode").isEqualTo(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
        verifyNoInteractions(retrieval);
    }

    private DataVersion version(Long id, String path) {
        DataVersion version = mock(DataVersion.class);
        when(version.getId()).thenReturn(id);
        when(version.getFilePath()).thenReturn(path);
        return version;
    }
}
