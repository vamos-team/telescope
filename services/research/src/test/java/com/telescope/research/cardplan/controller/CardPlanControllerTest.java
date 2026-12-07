package com.telescope.research.cardplan.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.exception.GlobalExceptionHandler;
import com.telescope.research.cardplan.dto.CardPlanResponse;
import com.telescope.research.cardplan.dto.CardPlanStartRequest;
import com.telescope.research.cardplan.dto.CardPlanStartResponse;
import com.telescope.research.cardplan.dto.CardPlanSummaryResponse;
import com.telescope.research.cardplan.service.CardPlanService;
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

/** 카드 구성 시작 요청 형식과 응답 코드(#527). 서비스는 목으로 둔다. */
class CardPlanControllerTest {

    CardPlanService cardPlanService = Mockito.mock(CardPlanService.class);
    CurrentUserProvider user = () -> 7L;
    MockMvc mvc = MockMvcBuilders.standaloneSetup(new CardPlanController(cardPlanService, user))
            .setControllerAdvice(new GlobalExceptionHandler())
            .build();

    @Test
    void 시작은_202와_작업_ID_배치안_ID를_돌려준다() throws Exception {
        when(cardPlanService.start(eq(7L), any())).thenReturn(new CardPlanStartResponse(11L, 21L));

        mvc.perform(start("{\"canvasId\": 3, \"prompt\": \"SKT 해킹 사태\"}"))
                .andExpect(status().isAccepted())
                .andExpect(jsonPath("$.data.jobId").value(11))
                .andExpect(jsonPath("$.data.planId").value(21));
        verify(cardPlanService).start(7L, new CardPlanStartRequest(3L, "SKT 해킹 사태"));
    }

    @Test
    void 캔버스가_없거나_문장이_비었거나_너무_길면_400_C001() throws Exception {
        for (String body : List.of("{\"prompt\": \"a\"}", "{\"canvasId\": 3, \"prompt\": \" \"}",
                "{\"canvasId\": 0, \"prompt\": \"a\"}",
                "{\"canvasId\": 3, \"prompt\": \"" + "가".repeat(CardPlanStartRequest.PROMPT_MAX + 1) + "\"}")) {
            mvc.perform(start(body))
                    .andExpect(status().isBadRequest())
                    .andExpect(jsonPath("$.error.code").value("C001"));
        }
        verify(cardPlanService, never()).start(any(), any());
    }

    @Test
    void 보기_권한이면_403_K002() throws Exception {
        when(cardPlanService.start(eq(7L), any())).thenThrow(new BusinessException(ErrorCode.CANVAS_EDIT_DENIED));

        mvc.perform(start("{\"canvasId\": 3, \"prompt\": \"a\"}"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("K002"));
    }

    @Test
    void 목록은_canvasId가_필요하고_요약을_돌려준다() throws Exception {
        when(cardPlanService.list(7L, 3L)).thenReturn(List.of(new CardPlanSummaryResponse(21L, 11L,
                JobStatus.SUCCEEDED, LocalDate.of(2026, 3, 31), "SKT 해킹 사태", 4, 7L, LocalDateTime.of(2026, 12, 7, 10, 0))));

        mvc.perform(get("/api/v1/card-plans").param("canvasId", "3"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].id").value(21))
                .andExpect(jsonPath("$.data[0].cardCount").value(4))
                .andExpect(jsonPath("$.data[0].asOfDate").value("2026-03-31"));
        mvc.perform(get("/api/v1/card-plans"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("C001"));
    }

    @Test
    void 하나는_배치안과_경고를_돌려주고_권한이_없으면_K001() throws Exception {
        when(cardPlanService.get(7L, 21L)).thenReturn(new CardPlanResponse(21L, 3L, 11L, JobStatus.SUCCEEDED, null,
                LocalDate.of(2026, 3, 31), "SKT 해킹 사태", 7L, 120L, LocalDateTime.of(2026, 12, 7, 10, 0), 1,
                List.of("경고"), Map.of("cards", List.of(Map.of("key", "p1", "kind", "dash", "panel", "pl_opm")),
                "links", List.of())));
        when(cardPlanService.get(7L, 22L)).thenThrow(new BusinessException(ErrorCode.CANVAS_ACCESS_DENIED));

        mvc.perform(get("/api/v1/card-plans/21"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.plan.cards[0].key").value("p1"))
                .andExpect(jsonPath("$.data.droppedCount").value(1))
                .andExpect(jsonPath("$.data.warnings[0]").value("경고"));
        mvc.perform(get("/api/v1/card-plans/22"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("K001"));
    }

    private static RequestBuilder start(String json) {
        return post("/api/v1/card-plans").contentType(MediaType.APPLICATION_JSON).content(json);
    }
}
