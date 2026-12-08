package com.telescope.research.prediction.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.exception.GlobalExceptionHandler;
import com.telescope.research.prediction.dto.EvaluationStartResponse;
import com.telescope.research.prediction.service.EvaluationService;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 예측 평가 시작의 응답 코드(화면 `startEvaluation`·`evaluationErrorMessage`가 기대하는 모양). 서비스는 목으로 둔다. */
class EvaluationControllerTest {

    EvaluationService evaluationService = Mockito.mock(EvaluationService.class);
    CurrentUserProvider user = () -> 7L;
    MockMvc mvc = MockMvcBuilders.standaloneSetup(new EvaluationController(evaluationService, user))
            .setControllerAdvice(new GlobalExceptionHandler())
            .build();

    @Test
    void 시작은_202와_작업_ID_평가_ID를_돌려준다() throws Exception {
        when(evaluationService.start(7L, 21L)).thenReturn(new EvaluationStartResponse(31L, 51L));

        mvc.perform(post("/api/v1/analyses/21/evaluations"))
                .andExpect(status().isAccepted())
                .andExpect(jsonPath("$.data.jobId").value(31))
                .andExpect(jsonPath("$.data.evaluationId").value(51));
    }

    @Test
    void 질문이_없거나_평가_기간_전이면_409이고_화면은_문구를_그대로_보인다() throws Exception {
        when(evaluationService.start(7L, 21L)).thenThrow(new BusinessException(ErrorCode.EVALUATION_NO_PREDICTION));
        when(evaluationService.start(7L, 22L)).thenThrow(new BusinessException(ErrorCode.EVALUATION_NOT_READY));

        mvc.perform(post("/api/v1/analyses/21/evaluations"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.code").value("P003"));
        mvc.perform(post("/api/v1/analyses/22/evaluations"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.code").value("P004"))
                .andExpect(jsonPath("$.error.message").value("다음 분기 자료가 아직 없습니다."));
    }

    @Test
    void 보기_권한이면_403_K002() throws Exception {
        when(evaluationService.start(7L, 21L)).thenThrow(new BusinessException(ErrorCode.CANVAS_EDIT_DENIED));

        mvc.perform(post("/api/v1/analyses/21/evaluations"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("K002"));
    }
}
