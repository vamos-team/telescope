package com.telescope.research.dashboard.controller;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.exception.GlobalExceptionHandler;
import com.telescope.research.dashboard.dto.DashboardResponse;
import com.telescope.research.dashboard.dto.FinancialMetricsQuery;
import com.telescope.research.dashboard.dto.MetricKeyResponse;
import com.telescope.research.dashboard.service.DashboardService;
import com.telescope.research.infra.retrieval.dto.DatasetResponse;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import java.math.BigDecimal;
import java.util.List;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 계정별·분기별 재무 수치 공개 조회의 요청 형식과 응답(#540). 서비스는 목으로 둔다. */
class FinancialMetricsControllerTest {

    DashboardService service = Mockito.mock(DashboardService.class);
    MockMvc mvc = MockMvcBuilders.standaloneSetup(new FinancialMetricsController(service))
            .setControllerAdvice(new GlobalExceptionHandler())
            .build();

    @Test
    void 고른_회사_계정_기간의_수치와_판_번호를_돌려준다() throws Exception {
        when(service.metrics(any())).thenReturn(new DashboardResponse(
                List.of(new DashboardResponse.Value("op", "SKT", "consolidated", "2025Q1", new BigDecimal("5.67E11"),
                        "KRW", "dart_OperatingIncomeLoss", "20250515000123:D310000", null, null)),
                List.of(), new DatasetResponse("loader-1", "2026-12-07T03:00:00Z", 7L)));

        mvc.perform(get("/api/v1/financials/metrics").param("companies", "SKT").param("metrics", "op")
                        .param("from", "2025Q1").param("to", "2025Q4"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.values[0].metric").value("op"))
                .andExpect(jsonPath("$.data.values[0].period").value("2025Q1"))
                .andExpect(jsonPath("$.data.dataset.dataVersionId").value(7));
        verify(service).metrics(new FinancialMetricsQuery("SKT", "op", "2025Q1", "2025Q4"));
    }

    @Test
    void 회사나_계정이_없거나_기간_형식이_틀리면_400_C001() throws Exception {
        mvc.perform(get("/api/v1/financials/metrics").param("metrics", "op"))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.error.code").value("C001"));
        mvc.perform(get("/api/v1/financials/metrics").param("companies", "SKT"))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.error.code").value("C001"));
        mvc.perform(get("/api/v1/financials/metrics").param("companies", "SKT").param("metrics", "op").param("from", "2025-1"))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.error.code").value("C001"));
        verify(service, never()).metrics(any());
    }

    @Test
    void 활성_판이_없으면_F002() throws Exception {
        when(service.metrics(any())).thenThrow(new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE));
        mvc.perform(get("/api/v1/financials/metrics").param("companies", "SKT").param("metrics", "op"))
                .andExpect(jsonPath("$.error.code").value("F002"));
    }

    @Test
    void 계정_키_목록을_돌려준다() throws Exception {
        when(service.metricKeys()).thenReturn(List.of(new MetricKeyResponse("rev", "매출(영업수익)", "flow", true, List.of("SKT"))));

        mvc.perform(get("/api/v1/financials/metrics/keys"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].id").value("rev"))
                .andExpect(jsonPath("$.data[0].quarterly").value(true))
                .andExpect(jsonPath("$.data[0].separateFor[0]").value("SKT"));
    }
}
