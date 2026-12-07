package com.telescope.research.datasync.controller;

import com.telescope.research.datasync.dto.DataSyncRunResponse;
import com.telescope.research.datasync.dto.DataSyncWarnings;
import com.telescope.research.datasync.entity.DataSyncRun;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.common.auth.JwtTokenProvider;
import com.telescope.common.auth.SecurityConfig;
import com.telescope.common.auth.SecurityContextCurrentUserProvider;
import com.telescope.common.config.ClockConfig;
import com.telescope.common.exception.GlobalExceptionHandler;
import com.telescope.research.job.entity.JobStatus;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import java.util.List;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 관리자 전용 적재 API. 실제 보안 설정(JWT, 역할)으로 확인하고 서비스는 목으로 둔다. */
@WebMvcTest(controllers = DataSyncController.class)
@Import({SecurityConfig.class, JwtTokenProvider.class, SecurityContextCurrentUserProvider.class, ClockConfig.class,
        GlobalExceptionHandler.class})
class DataSyncControllerTest {

    @Autowired MockMvc mvc;
    @Autowired JwtTokenProvider tokens;
    @MockitoBean DataSyncService service;

    DataSyncRunResponse response(JobStatus status) {
        return new DataSyncRunResponse(5L, "dart_xbrl", 1L, null, 11L, status, null, null, null, null, false,
                status == JobStatus.SUCCEEDED ? new DataSyncWarnings(List.of("documents"), 1, 2, List.of(), false, null) : null,
                false);
    }

    String admin() {
        return "Bearer " + tokens.issue(1L, "ADMIN").accessToken();
    }

    @Test
    void 관리자가_시작하면_202와_실행을_돌려준다() throws Exception {
        DataSyncRun run = org.mockito.Mockito.mock(DataSyncRun.class);
        when(service.start(1L, false)).thenReturn(new DataSyncService.StartResult(run, true));
        when(service.describe(run)).thenReturn(response(JobStatus.QUEUED));

        mvc.perform(post("/api/v1/data-sync-runs").header(HttpHeaders.AUTHORIZATION, admin()))
                .andExpect(status().isAccepted())
                .andExpect(jsonPath("$.data.id").value(5))
                .andExpect(jsonPath("$.data.jobId").value(11));
    }

    @Test
    void 이미_진행_중이면_200과_그_실행을_돌려준다() throws Exception {
        DataSyncRun run = org.mockito.Mockito.mock(DataSyncRun.class);
        when(service.start(1L, false)).thenReturn(new DataSyncService.StartResult(run, false));
        when(service.describe(run)).thenReturn(response(JobStatus.RUNNING));

        mvc.perform(post("/api/v1/data-sync-runs").header(HttpHeaders.AUTHORIZATION, admin()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value("RUNNING"));
    }

    @Test
    void 관리자가_아니면_403_A004이고_시작하지_않는다() throws Exception {
        String user = "Bearer " + tokens.issue(7L, "USER").accessToken();

        mvc.perform(post("/api/v1/data-sync-runs").header(HttpHeaders.AUTHORIZATION, user))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("A004"));
        mvc.perform(get("/api/v1/data-sync-runs").header(HttpHeaders.AUTHORIZATION, user))
                .andExpect(status().isForbidden());
        verify(service, never()).start(any(), anyBoolean());
    }

    @Test
    void 토큰이_없으면_401() throws Exception {
        mvc.perform(post("/api/v1/data-sync-runs")).andExpect(status().isUnauthorized());
    }

    @Test
    void 관리자는_최근_실행을_본다() throws Exception {
        when(service.recentRuns()).thenReturn(List.of(response(JobStatus.SUCCEEDED)));

        mvc.perform(get("/api/v1/data-sync-runs").header(HttpHeaders.AUTHORIZATION, admin()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].status").value("SUCCEEDED"))
                .andExpect(jsonPath("$.data[0].warnings.failedSteps[0]").value("documents"))
                .andExpect(jsonPath("$.data[0].warnings.rawOnly").value(1))
                .andExpect(jsonPath("$.data[0].warnings.parsePending").value(2));
    }

    @Test
    void 본문에_force가_있으면_다시_만들기로_시작하고_없거나_false면_건너뛰기를_허용한다() throws Exception {
        DataSyncRun run = org.mockito.Mockito.mock(DataSyncRun.class);
        when(service.start(eq(1L), anyBoolean())).thenReturn(new DataSyncService.StartResult(run, true));
        when(service.describe(run)).thenReturn(response(JobStatus.QUEUED));

        mvc.perform(post("/api/v1/data-sync-runs").header(HttpHeaders.AUTHORIZATION, admin())
                        .contentType(MediaType.APPLICATION_JSON).content("{\"force\":true}"))
                .andExpect(status().isAccepted());
        verify(service).start(1L, true);

        mvc.perform(post("/api/v1/data-sync-runs").header(HttpHeaders.AUTHORIZATION, admin())
                        .contentType(MediaType.APPLICATION_JSON).content("{\"force\":false}"))
                .andExpect(status().isAccepted());
        mvc.perform(post("/api/v1/data-sync-runs").header(HttpHeaders.AUTHORIZATION, admin())
                        .contentType(MediaType.APPLICATION_JSON).content("{}"))
                .andExpect(status().isAccepted());
        verify(service, org.mockito.Mockito.times(2)).start(1L, false);
    }

    @Test
    void 이력에_판_유지_이유와_다시_만들기_여부가_나온다() throws Exception {
        DataSyncRunResponse kept = new DataSyncRunResponse(6L, "dart_xbrl", null, null, 12L, JobStatus.SUCCEEDED,
                null, null, null, null, false,
                new DataSyncWarnings(List.of(), 0, 0, List.of(), true, DataSyncWarnings.KEPT_UNCHANGED), true);
        when(service.recentRuns()).thenReturn(List.of(kept));

        mvc.perform(get("/api/v1/data-sync-runs").header(HttpHeaders.AUTHORIZATION, admin()))
                .andExpect(jsonPath("$.data[0].warnings.versionKept").value(true))
                .andExpect(jsonPath("$.data[0].warnings.keptReason").value("unchanged"))
                .andExpect(jsonPath("$.data[0].forceRebuild").value(true));
    }
}
