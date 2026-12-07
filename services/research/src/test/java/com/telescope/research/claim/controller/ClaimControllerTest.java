package com.telescope.research.claim.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.exception.GlobalExceptionHandler;
import com.telescope.research.claim.dto.ClaimResponse;
import com.telescope.research.claim.dto.ClaimStartRequest;
import com.telescope.research.claim.dto.ClaimStartResponse;
import com.telescope.research.claim.dto.ClaimSummaryResponse;
import com.telescope.research.claim.service.ClaimService;
import com.telescope.research.job.entity.JobStatus;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.RequestBuilder;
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

/** 주장 만들기 시작 요청 형식과 응답 코드(#498). 서비스는 목으로 둔다. */
class ClaimControllerTest {

    ClaimService claimService = Mockito.mock(ClaimService.class);
    CurrentUserProvider user = () -> 7L;
    MockMvc mvc = MockMvcBuilders.standaloneSetup(new ClaimController(claimService, user))
            .setControllerAdvice(new GlobalExceptionHandler())
            .build();

    @Test
    void 시작은_202와_작업_ID_주장_ID를_돌려준다() throws Exception {
        when(claimService.start(eq(7L), any())).thenReturn(new ClaimStartResponse(11L, 31L));

        mvc.perform(start("{\"canvasId\": 3, \"selectedCardIds\": [\"c1\", \"c2\"], \"userPrompt\": \"설비투자가 과하다\"}"))
                .andExpect(status().isAccepted())
                .andExpect(jsonPath("$.data.jobId").value(11))
                .andExpect(jsonPath("$.data.claimId").value(31));
        verify(claimService).start(7L, new ClaimStartRequest(3L, List.of("c1", "c2"), "설비투자가 과하다"));
    }

    @Test
    void 카드나_주장_방향이_비었거나_형식이_틀리면_400_C001() throws Exception {
        for (String body : List.of(
                "{\"selectedCardIds\": [\"c1\"], \"userPrompt\": \"a\"}",
                "{\"canvasId\": 3, \"selectedCardIds\": [], \"userPrompt\": \"a\"}",
                "{\"canvasId\": 3, \"selectedCardIds\": [\" \"], \"userPrompt\": \"a\"}",
                "{\"canvasId\": 3, \"selectedCardIds\": [\"c1\"], \"userPrompt\": \" \"}",
                "{\"canvasId\": 3, \"selectedCardIds\": [\"c1\"], \"userPrompt\": \"" + "가".repeat(2001) + "\"}")) {
            mvc.perform(start(body))
                    .andExpect(status().isBadRequest())
                    .andExpect(jsonPath("$.error.code").value("C001"));
        }
        verify(claimService, never()).start(any(), any());
    }

    @Test
    void 보기_권한이면_403_K002() throws Exception {
        when(claimService.start(eq(7L), any())).thenThrow(new BusinessException(ErrorCode.CANVAS_EDIT_DENIED));

        mvc.perform(start("{\"canvasId\": 3, \"selectedCardIds\": [\"c1\"], \"userPrompt\": \"a\"}"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("K002"));
    }

    @Test
    void 목록은_canvasId가_필요하고_요약을_돌려준다() throws Exception {
        when(claimService.list(7L, 3L)).thenReturn(List.of(new ClaimSummaryResponse(31L, 11L, JobStatus.SUCCEEDED,
                LocalDate.of(2026, 3, 31), "설비투자가 과하다", List.of("c1"), "설비투자 증가는 과하다", 7L,
                LocalDateTime.of(2026, 12, 7, 10, 0))));

        mvc.perform(get("/api/v1/claims").param("canvasId", "3"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].id").value(31))
                .andExpect(jsonPath("$.data[0].statement").value("설비투자 증가는 과하다"))
                .andExpect(jsonPath("$.data[0].selectedCardIds[0]").value("c1"));
        mvc.perform(get("/api/v1/claims"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("C001"));
    }

    @Test
    void 하나는_주장과_경고를_돌려주고_권한이_없으면_K001() throws Exception {
        when(claimService.get(7L, 31L)).thenReturn(new ClaimResponse(31L, 3L, 11L, JobStatus.SUCCEEDED, null,
                LocalDate.of(2026, 3, 31), "설비투자가 과하다", List.of("c1"), 7L, 120L,
                LocalDateTime.of(2026, 12, 7, 10, 0), List.of("재무 데이터 판이 없습니다."),
                List.of(Map.of("cardId", "d1", "reason", "DASH_NOT_SUPPORTED")), 1,
                Map.of("statement", "설비투자 증가는 과하다")));
        when(claimService.get(7L, 32L)).thenThrow(new BusinessException(ErrorCode.CANVAS_ACCESS_DENIED));

        mvc.perform(get("/api/v1/claims/31"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.claim.statement").value("설비투자 증가는 과하다"))
                .andExpect(jsonPath("$.data.warnings[0]").value("재무 데이터 판이 없습니다."))
                .andExpect(jsonPath("$.data.skippedCards[0].cardId").value("d1"))
                .andExpect(jsonPath("$.data.droppedCiteCount").value(1));
        mvc.perform(get("/api/v1/claims/32"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("K001"));
    }

    private static RequestBuilder start(String json) {
        return post("/api/v1/claims").contentType(MediaType.APPLICATION_JSON).content(json);
    }
}
