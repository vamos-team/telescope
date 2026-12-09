package com.telescope.research.analystinsight.controller;

import com.telescope.common.auth.JwtTokenProvider;
import com.telescope.common.auth.SecurityConfig;
import com.telescope.common.auth.SecurityContextCurrentUserProvider;
import com.telescope.common.config.ClockConfig;
import com.telescope.common.exception.GlobalExceptionHandler;
import com.telescope.research.analystinsight.dto.AnalystInsightResponse;
import com.telescope.research.analystinsight.dto.AnalystInsightStarted;
import com.telescope.research.analystinsight.dto.AnalystInsightStatus;
import com.telescope.research.analystinsight.service.AnalystInsightService;
import com.telescope.research.analystinsight.service.AnalystInsightTransfer;
import com.telescope.research.analystview.dto.AnalystViewStartResponse;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import java.time.LocalDate;
import java.util.List;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 둘러보기 연간 애널리스트 Agent API(#669). 실제 보안 설정(JWT, 역할)으로 확인하고 서비스는 목으로 둔다. */
@WebMvcTest(controllers = AnalystInsightController.class)
@Import({SecurityConfig.class, JwtTokenProvider.class, SecurityContextCurrentUserProvider.class, ClockConfig.class,
        GlobalExceptionHandler.class})
class AnalystInsightControllerTest {

    @Autowired MockMvc mvc;
    @Autowired JwtTokenProvider tokens;
    @MockitoBean AnalystInsightService service;
    @MockitoBean AnalystInsightTransfer transfer;

    String bearer(long id, String role) {
        return "Bearer " + tokens.issue(id, role).accessToken();
    }

    @Test
    void 로그인한_사용자는_회사_연도_결과를_조회한다() throws Exception {
        when(service.get("KT", 2025)).thenReturn(new AnalystInsightResponse("KT", 2025, AnalystInsightStatus.PENDING,
                3L, 11L, LocalDate.of(2025, 12, 31), 9L, null, null, null, null));

        mvc.perform(get("/api/v1/analyst-insights").param("company", "KT").param("year", "2025")
                        .header(HttpHeaders.AUTHORIZATION, bearer(7L, "USER")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value("PENDING"))
                .andExpect(jsonPath("$.data.asOfDate").value("2025-12-31"));
        mvc.perform(get("/api/v1/analyst-insights").param("company", "KT").param("year", "2025"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void 관리자만_실행하고_본문이_없으면_전체를_만든다() throws Exception {
        when(service.generateByAdmin(1L, null, null)).thenReturn(List.of(new AnalystInsightStarted(3L, 11L, "SKT", 2025)));

        mvc.perform(post("/api/v1/analyst-insights/runs").header(HttpHeaders.AUTHORIZATION, bearer(1L, "ADMIN")))
                .andExpect(status().isAccepted())
                .andExpect(jsonPath("$.data[0].analystInsightId").value(3));
        mvc.perform(post("/api/v1/analyst-insights/runs").header(HttpHeaders.AUTHORIZATION, bearer(1L, "ADMIN"))
                        .contentType(MediaType.APPLICATION_JSON).content("{\"company\": \"KT\", \"year\": 2024}"))
                .andExpect(status().isAccepted());
        verify(service).generateByAdmin(1L, "KT", 2024);

        mvc.perform(post("/api/v1/analyst-insights/runs").header(HttpHeaders.AUTHORIZATION, bearer(7L, "USER")))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("A004"));
        verify(service, never()).generateByAdmin(org.mockito.ArgumentMatchers.eq(7L), any(), any());
    }

    @Test
    void 캔버스로_옮기면_201과_캔버스_실행_번호를_돌려주고_형식이_틀리면_400이다() throws Exception {
        when(transfer.toCanvas(org.mockito.ArgumentMatchers.eq(7L), org.mockito.ArgumentMatchers.eq(3L), any(), any()))
                .thenReturn(new AnalystViewStartResponse(21L, 8L));
        String body = "{\"canvasId\": 5, \"cards\": [{\"id\": \"0d9f3c1e-0000-4000-8000-000000000001\", "
                + "\"tableId\": \"20250314000111:D320000\", \"rows\": [5], \"cols\": [0]}]}";

        mvc.perform(post("/api/v1/analyst-insights/3/to-canvas").header(HttpHeaders.AUTHORIZATION, bearer(7L, "USER"))
                        .contentType(MediaType.APPLICATION_JSON).content(body))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.data.analystViewId").value(8))
                .andExpect(jsonPath("$.data.jobId").value(21));
        mvc.perform(post("/api/v1/analyst-insights/3/to-canvas").header(HttpHeaders.AUTHORIZATION, bearer(7L, "USER"))
                        .contentType(MediaType.APPLICATION_JSON).content("{\"cards\": []}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("C001"));
    }
}
