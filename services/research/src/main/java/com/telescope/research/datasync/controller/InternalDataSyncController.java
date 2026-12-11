package com.telescope.research.datasync.controller;

import com.telescope.common.response.ApiResponse;
import com.telescope.research.datasync.dto.DataSyncActiveResponse;
import com.telescope.research.datasync.service.DataSyncService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * 적재 내부 API(#871). 내부 키({@code X-Internal-Api-Key})로만 열린다. 결정 이유는 {@code docs/backend/job-queue.md} Q11.
 */
@RestController
@RequestMapping("/internal/v1/data-sync-runs")
@RequiredArgsConstructor
public class InternalDataSyncController {

    private final DataSyncService dataSyncService;

    /**
     * 지금 진행 중인 적재. CD가 적재 중에 ingestion-worker를 바꾸지 않으려고 본다. 저장된 상태만 읽고 ai를 부르지 않는다.
     */
    @GetMapping("/active")
    public ApiResponse<DataSyncActiveResponse> active() {
        return ApiResponse.success(dataSyncService.activeRun());
    }
}
