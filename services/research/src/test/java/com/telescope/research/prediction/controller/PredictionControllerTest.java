package com.telescope.research.prediction.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.exception.GlobalExceptionHandler;
import com.telescope.research.prediction.dto.PredictionStartResponse;
import com.telescope.research.prediction.service.PredictionService;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 질문 생성 시작의 응답 코드. 서비스는 목으로 둔다. */
class PredictionControllerTest {

    PredictionService predictionService = Mockito.mock(PredictionService.class);
    CurrentUserProvider user = () -> 7L;
    MockMvc mvc = MockMvcBuilders.standaloneSetup(new PredictionController(predictionService, user))
            .setControllerAdvice(new GlobalExceptionHandler())
            .build();

    @Test
    void 시작은_202와_작업_ID_질문_생성_ID를_돌려준다() throws Exception {
        when(predictionService.start(7L, 21L)).thenReturn(new PredictionStartResponse(31L, 41L));

        mvc.perform(post("/api/v1/analyses/21/questions"))
                .andExpect(status().isAccepted())
                .andExpect(jsonPath("$.data.jobId").value(31))
                .andExpect(jsonPath("$.data.predictionId").value(41));
    }

    @Test
    void 근거가_충분한_주장이_없거나_검토가_안_끝났으면_409() throws Exception {
        when(predictionService.start(7L, 21L)).thenThrow(new BusinessException(ErrorCode.PREDICTION_NO_SUPPORTED_CLAIM));
        when(predictionService.start(7L, 22L)).thenThrow(new BusinessException(ErrorCode.PREDICTION_ANALYSIS_NOT_DONE));

        mvc.perform(post("/api/v1/analyses/21/questions"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.code").value("P001"))
                .andExpect(jsonPath("$.error.message").value("근거가 충분한 주장이 없습니다."));
        mvc.perform(post("/api/v1/analyses/22/questions"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.code").value("P002"));
    }
}
