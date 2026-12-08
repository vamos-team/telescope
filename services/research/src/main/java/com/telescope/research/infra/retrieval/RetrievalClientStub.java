package com.telescope.research.infra.retrieval;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.dashboard.dto.ChartRequest;
import com.telescope.research.dashboard.dto.ChartSpecResponse;
import com.telescope.research.dashboard.dto.DashboardResponse;
import com.telescope.research.dashboard.dto.MetricKeyResponse;
import com.telescope.research.infra.retrieval.dto.DocumentSearchResult;
import com.telescope.research.document.dto.DocumentUnit;
import com.telescope.research.document.dto.DocumentUnitText;
import com.telescope.research.filing.dto.FilingDocumentTable;
import com.telescope.research.filing.dto.FilingNoteQuery;
import com.telescope.research.filing.dto.FilingNoteTable;
import com.telescope.research.filing.dto.FilingSearchItem;
import com.telescope.research.filing.dto.FilingTableResponse;
import com.telescope.research.document.dto.NewsDocumentResponse;
import com.telescope.research.infra.retrieval.dto.NewsSearchResult;

import java.time.LocalDate;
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
    public List<DocumentUnit> documentUnits(String docVersion) {
        throw new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }

    @Override
    public DocumentUnitText documentUnit(String docVersion, String unitId) {
        throw new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }

    @Override
    public FilingDocumentTable documentTable(RetrievalVersion version, String tableId) {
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

    /** retrieval이 없으면 문서도 찾을 수 없다({@code F002}). */
    @Override
    public DocumentSearchResult searchDocuments(RetrievalVersion version, String embed, LocalDate asOfDate, String query,
                                                int limit, String corpCode, List<SearchDocument> documents) {
        throw new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }

    /** retrieval이 없으면 계정 키도 받을 수 없다(지표 조회와 같이 {@code F002}). */
    @Override
    public List<MetricKeyResponse> metricKeys() {
        throw new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }

    @Override
    public ChartSpecResponse chart(RetrievalVersion version, LocalDate asOfDate, ChartRequest request) {
        throw new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }
    /** retrieval이 없으면 뉴스도 찾을 수 없다({@code F002}). */
    @Override
    public NewsSearchResult searchNews(RetrievalVersion version, String q, List<String> companies, int limit) {
        throw new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }

    /** retrieval이 없으면 기사도 열 수 없다({@code F002}). */
    @Override
    public NewsDocumentResponse newsArticle(RetrievalVersion version, String articleId) {
        throw new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }
}
