package com.telescope.research.infra.retrieval;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.dashboard.dto.DashboardResponse;
import com.telescope.research.filing.dto.FilingNoteQuery;
import com.telescope.research.filing.dto.FilingNoteTable;
import com.telescope.research.filing.dto.FilingSearchItem;
import com.telescope.research.filing.dto.FilingTableResponse;

import java.util.List;

/** 연결을 켜기 전에는 명시적으로 거절한다. 빈 결과를 실제 조회 결과처럼 반환하지 않는다. */
public class RetrievalClientStub implements RetrievalClient {
    @Override
    public FilingTableResponse table(RetrievalVersion version, String tableId) {
        throw new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }

    @Override
    public List<FilingNoteTable> noteTables(RetrievalVersion version, FilingNoteQuery query) {
        throw new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }

    @Override
    public List<FilingSearchItem> search(RetrievalVersion version, String query) {
        throw new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }

    @Override
    public DashboardResponse metrics(RetrievalVersion version, List<String> companies, List<String> metrics,
                                     String from, String to) {
        throw new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }
}
