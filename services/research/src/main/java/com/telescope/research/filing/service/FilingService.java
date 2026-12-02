package com.telescope.research.filing.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.filing.dto.FilingSearchItem;
import com.telescope.research.filing.dto.FilingTableResponse;
import com.telescope.research.infra.retrieval.RetrievalClient;
import com.telescope.research.infra.retrieval.RetrievalVersion;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.List;

@Service
@RequiredArgsConstructor
public class FilingService {
    private final DataSyncService dataSync;
    private final RetrievalClient retrieval;

    public FilingTableResponse table(String tableId) {
        if (!tableId.matches("[0-9]{14}:D[0-9]{6}")) {
            throw new BusinessException(ErrorCode.RESOURCE_NOT_FOUND);
        }
        return retrieval.table(version(), tableId);
    }

    public List<FilingSearchItem> search(String query) {
        return retrieval.search(version(), query.strip());
    }

    // DB 조회 트랜잭션은 activeVersion 안에서 끝나고, HTTP 호출 중에는 유지하지 않는다.
    private RetrievalVersion version() {
        return dataSync.activeVersion().map(v -> new RetrievalVersion(v.getId(), v.getFilePath()))
                .orElseThrow(() -> new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE));
    }
}
