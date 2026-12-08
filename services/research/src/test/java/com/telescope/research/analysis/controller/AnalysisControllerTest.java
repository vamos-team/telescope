package com.telescope.research.analysis.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.exception.GlobalExceptionHandler;
import com.telescope.research.analysis.dto.AnalysisResponse;
import com.telescope.research.analysis.dto.AnalysisStartRequest;
import com.telescope.research.analysis.dto.AnalysisStartResponse;
import com.telescope.research.analysis.dto.AnalysisSummaryResponse;
import com.telescope.research.analysis.service.AnalysisService;
import com.telescope.research.job.entity.JobStatus;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 분석 시작 요청 형식과 응답 코드. 서비스는 목으로 둔다. */
class AnalysisControllerTest {

    AnalysisService analysisService = Mockito.mock(AnalysisService.class);
    CurrentUserProvider user = () -> 7L;
    MockMvc mvc = MockMvcBuilders.standaloneSetup(new AnalysisController(analysisService, user))
            .setControllerAdvice(new GlobalExceptionHandler())
            .build();

    @Test
    void 시작은_202와_작업_ID_분석_ID를_돌려준다() throws Exception {
        when(analysisService.start(eq(7L), any())).thenReturn(new AnalysisStartResponse(11L, 21L));

        mvc.perform(start("{\"canvasId\": 3, \"userInput\": \"설비투자 위주로\"}"))
                .andExpect(status().isAccepted())
                .andExpect(jsonPath("$.data.jobId").value(11))
                .andExpect(jsonPath("$.data.analysisId").value(21));
        verify(analysisService).start(7L, new AnalysisStartRequest(3L, "설비투자 위주로"));
    }

    @Test
    void 캔버스가_없거나_검토_기준이_너무_길면_400_C001() throws Exception {
        mvc.perform(start("{\"userInput\": \"a\"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("C001"));
        String tooLong = "가".repeat(AnalysisStartRequest.USER_INPUT_MAX + 1);
        mvc.perform(start("{\"canvasId\": 3, \"userInput\": \"" + tooLong + "\"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("C001"));
        verify(analysisService, never()).start(any(), any());
    }

    @Test
    void 보기_권한이면_403_K002() throws Exception {
        when(analysisService.start(eq(7L), any())).thenThrow(new BusinessException(ErrorCode.CANVAS_EDIT_DENIED));

        mvc.perform(start("{\"canvasId\": 3}"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("K002"));
    }

    @Test
    void 목록은_canvasId가_필요하고_요약을_돌려준다() throws Exception {
        when(analysisService.list(7L, 3L)).thenReturn(List.of(new AnalysisSummaryResponse(21L, 11L, JobStatus.RUNNING,
                LocalDate.of(2026, 3, 31), null, 7L, 120L, LocalDateTime.of(2026, 12, 1, 10, 0))));

        mvc.perform(get("/api/v1/analyses").param("canvasId", "3"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].id").value(21))
                .andExpect(jsonPath("$.data[0].status").value("RUNNING"))
                .andExpect(jsonPath("$.data[0].asOfDate").value("2026-03-31"));
        mvc.perform(get("/api/v1/analyses"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("C001"));
    }

    @Test
    void 하나는_검토_결과와_경고를_돌려주고_권한이_없으면_K001() throws Exception {
        when(analysisService.get(7L, 21L)).thenReturn(new AnalysisResponse(21L, 3L, 11L, JobStatus.SUCCEEDED, null,
                LocalDate.of(2026, 3, 31), "설비투자", 7L, 120L, LocalDateTime.of(2026, 12, 1, 10, 0),
                List.of("재무 데이터 판이 없습니다."), List.of(Map.of("cardId", "d1", "reason", "DASH_NOT_SUPPORTED")),
                2, Map.of("overall", Map.of("verdict", "보통")), null, null, null, null, null));
        when(analysisService.get(7L, 22L)).thenThrow(new BusinessException(ErrorCode.CANVAS_ACCESS_DENIED));

        mvc.perform(get("/api/v1/analyses/21"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.review.overall.verdict").value("보통"))
                .andExpect(jsonPath("$.data.warnings[0]").value("재무 데이터 판이 없습니다."))
                .andExpect(jsonPath("$.data.skippedCards[0].cardId").value("d1"))
                .andExpect(jsonPath("$.data.droppedCiteCount").value(2))
                .andExpect(jsonPath("$.data.questions").doesNotExist())
                .andExpect(jsonPath("$.data.report").doesNotExist());
        mvc.perform(get("/api/v1/analyses/22"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("K001"));
    }

    private static org.springframework.test.web.servlet.RequestBuilder start(String json) {
        return post("/api/v1/analyses").contentType(MediaType.APPLICATION_JSON).content(json);
    }
}
