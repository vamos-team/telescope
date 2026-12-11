package com.telescope.research.datasync.controller;

import com.telescope.common.auth.InternalApiKeyFilter;
import com.telescope.common.auth.JwtTokenProvider;
import com.telescope.common.auth.SecurityConfig;
import com.telescope.common.auth.SecurityContextCurrentUserProvider;
import com.telescope.common.config.ClockConfig;
import com.telescope.common.exception.GlobalExceptionHandler;
import com.telescope.research.datasync.dto.DataSyncActiveResponse;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.job.entity.JobStatus;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpHeaders;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import java.time.LocalDateTime;

import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 진행 중인 적재 내부 API(#871). 실제 보안 설정으로 내부 키만 통과하는지 보고, 서비스는 목으로 둔다. */
@WebMvcTest(controllers = InternalDataSyncController.class, properties = "app.internal-api-key=test-internal-key")
@Import({SecurityConfig.class, JwtTokenProvider.class, SecurityContextCurrentUserProvider.class, ClockConfig.class,
        GlobalExceptionHandler.class})
class InternalDataSyncControllerTest {

    private static final String PATH = "/internal/v1/data-sync-runs/active";
    private static final String KEY = "test-internal-key";

    @Autowired MockMvc mvc;
    @Autowired JwtTokenProvider tokens;
    @MockitoBean DataSyncService service;

    @Test
    void 내부_키로_진행_중인_적재를_본다() throws Exception {
        when(service.activeRun()).thenReturn(new DataSyncActiveResponse(true, 5L, 11L, JobStatus.RUNNING,
                LocalDateTime.of(2026, 12, 11, 3, 0), LocalDateTime.of(2026, 12, 11, 3, 0, 5)));

        mvc.perform(get(PATH).header(InternalApiKeyFilter.HEADER, KEY))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.running").value(true))
                .andExpect(jsonPath("$.data.runId").value(5))
                .andExpect(jsonPath("$.data.jobId").value(11))
                .andExpect(jsonPath("$.data.status").value("RUNNING"));
    }

    @Test
    void 진행_중인_적재가_없으면_running만_false다() throws Exception {
        when(service.activeRun()).thenReturn(DataSyncActiveResponse.none());

        mvc.perform(get(PATH).header(InternalApiKeyFilter.HEADER, KEY))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.running").value(false))
                .andExpect(jsonPath("$.data.runId").doesNotExist());
    }

    @Test
    void 내부_키가_없거나_틀리면_401_A002이고_조회하지_않는다() throws Exception {
        mvc.perform(get(PATH))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("A002"));
        mvc.perform(get(PATH).header(InternalApiKeyFilter.HEADER, "wrong"))
                .andExpect(status().isUnauthorized());
        verify(service, never()).activeRun();
    }

    @Test
    void 관리자_토큰만으로는_열리지_않는다() throws Exception {
        String admin = "Bearer " + tokens.issue(1L, "ADMIN").accessToken();

        mvc.perform(get(PATH).header(HttpHeaders.AUTHORIZATION, admin))
                .andExpect(status().isUnauthorized());
        verify(service, never()).activeRun();
    }
}
