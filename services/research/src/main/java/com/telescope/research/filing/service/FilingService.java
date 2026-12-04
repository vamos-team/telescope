package com.telescope.research.filing.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.filing.dto.FilingDocumentTable;
import com.telescope.research.filing.dto.FilingNoteQuery;
import com.telescope.research.filing.dto.FilingNoteTable;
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
        if (!FilingTableResponse.isTableId(tableId)) {
            throw new BusinessException(ErrorCode.RESOURCE_NOT_FOUND);
        }
        return retrieval.table(version(), tableId);
    }

    /** 공시 하나에서 주석 번호와 연결·별도 구분이 같은 주석 표를 찾는다. 없으면 빈 목록이다. */
    public List<FilingNoteTable> noteTables(FilingNoteQuery query) {
        return retrieval.noteTables(version(), query);
    }

    /** 공시 원문·IR 자료 안의 표를 글자 그대로 읽는다. */
    public FilingDocumentTable documentTable(String tableId) {
        if (!FilingDocumentTable.isTableId(tableId)) {
            throw new BusinessException(ErrorCode.RESOURCE_NOT_FOUND);
        }
        return retrieval.documentTable(version(), tableId);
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
