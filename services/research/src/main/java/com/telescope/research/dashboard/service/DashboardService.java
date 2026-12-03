package com.telescope.research.dashboard.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.dashboard.dto.DashboardQuery;
import com.telescope.research.dashboard.dto.DashboardResponse;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.infra.retrieval.RetrievalClient;
import com.telescope.research.infra.retrieval.RetrievalVersion;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.List;

@Service
@RequiredArgsConstructor
public class DashboardService {
    private final DataSyncService dataSync;
    private final RetrievalClient retrieval;

    public DashboardResponse get(DashboardQuery query) {
        query.validateRange();
        List<String> companies = query.companyList();
        List<String> metrics = query.metricList();
        RetrievalVersion version = dataSync.activeVersion().map(v -> new RetrievalVersion(v.getId(), v.getFilePath()))
                .orElseThrow(() -> new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE));
        return retrieval.metrics(version, companies, metrics, query.from(), query.to());
    }
}
