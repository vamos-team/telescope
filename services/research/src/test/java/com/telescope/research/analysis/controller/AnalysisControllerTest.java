package com.telescope.research.analysis.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.exception.GlobalExceptionHandler;
import com.telescope.research.analysis.dto.AnalysisStartRequest;
import com.telescope.research.analysis.dto.AnalysisStartResponse;
import com.telescope.research.analysis.service.AnalysisService;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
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

    private static org.springframework.test.web.servlet.RequestBuilder start(String json) {
        return post("/api/v1/analyses").contentType(MediaType.APPLICATION_JSON).content(json);
    }
}
