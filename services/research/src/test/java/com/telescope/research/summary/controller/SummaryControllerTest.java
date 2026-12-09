package com.telescope.research.summary.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.exception.GlobalExceptionHandler;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.summary.dto.SummaryListItem;
import com.telescope.research.summary.dto.SummaryResponse;
import com.telescope.research.summary.dto.SummaryStartRequest;
import com.telescope.research.summary.dto.SummaryStartResponse;
import com.telescope.research.summary.service.SummaryService;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 정리 시작 요청 형식·보낸 곳과 응답 코드(#630). 서비스는 목으로 둔다. */
class SummaryControllerTest {

    SummaryService summaryService = Mockito.mock(SummaryService.class);
    CurrentUserProvider user = () -> 7L;
    MockMvc mvc = MockMvcBuilders.standaloneSetup(new SummaryController(summaryService, user))
            .setControllerAdvice(new GlobalExceptionHandler())
            .build();

    @Test
    void 시작은_202와_작업_ID_정리_ID를_돌려주고_보낸_곳을_남긴다() throws Exception {
        when(summaryService.start(eq(7L), any(), anyString())).thenReturn(new SummaryStartResponse(11L, 31L));

        mvc.perform(start("{\"canvasId\": 3, \"selectedCardIds\": [\"a\", \"b\"], \"instruction\": \"세 줄로\"}"))
                .andExpect(status().isAccepted())
                .andExpect(jsonPath("$.data.jobId").value(11))
                .andExpect(jsonPath("$.data.summaryId").value(31));
        verify(summaryService).start(7L, new SummaryStartRequest(3L, List.of("a", "b"), "세 줄로"), "web");

        String body = "{\"canvasId\": 3, \"selectedCardIds\": [\"a\"], \"instruction\": \"x\"}";
        mvc.perform(start(body).header("X-Client-Source", "stela")).andExpect(status().isAccepted());
        mvc.perform(start(body).header("User-Agent", "stela/0.3.1")).andExpect(status().isAccepted());
        verify(summaryService, Mockito.times(2)).start(7L, new SummaryStartRequest(3L, List.of("a"), "x"), "stela");
    }

    @Test
    void 캔버스나_카드_목록이_빠졌거나_빈_카드_ID면_400_C001() throws Exception {
        // 지시(instruction)는 받지 않는다(#660, #663). 없어도 거절하지 않는다(아래 테스트)
        for (String body : List.of(
                "{\"selectedCardIds\": [\"a\"], \"instruction\": \"x\"}",
                "{\"canvasId\": 3, \"instruction\": \"x\"}",
                "{\"canvasId\": 0, \"selectedCardIds\": [\"a\"], \"instruction\": \"x\"}",
                "{\"canvasId\": 3, \"selectedCardIds\": [\" \"], \"instruction\": \"x\"}")) {
            mvc.perform(start(body))
                    .andExpect(status().isBadRequest())
                    .andExpect(jsonPath("$.error.code").value("C001"));
        }
        verify(summaryService, never()).start(any(), any(), any());
    }

    @Test
    void 지시_없이_시작해도_받는다() throws Exception {
        when(summaryService.start(eq(7L), any(), anyString())).thenReturn(new SummaryStartResponse(11L, 21L));

        mvc.perform(start("{\"canvasId\": 3, \"selectedCardIds\": [\"a\"]}"))
                .andExpect(status().isAccepted());
    }

    @Test
    void 서비스가_계약_문구로_거절하면_400_C001과_그_문구가_나간다() throws Exception {
        when(summaryService.start(eq(7L), any(), anyString()))
                .thenThrow(new BusinessException(ErrorCode.INVALID_INPUT, "요약할 근거 카드를 하나 이상 골라 주세요."));

        mvc.perform(start("{\"canvasId\": 3, \"selectedCardIds\": [], \"instruction\": \"x\"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("C001"))
                .andExpect(jsonPath("$.error.message").value("요약할 근거 카드를 하나 이상 골라 주세요."));
    }

    @Test
    void 보기_권한이면_403_K002() throws Exception {
        when(summaryService.start(eq(7L), any(), anyString())).thenThrow(new BusinessException(ErrorCode.CANVAS_EDIT_DENIED));

        mvc.perform(start("{\"canvasId\": 3, \"selectedCardIds\": [\"a\"], \"instruction\": \"x\"}"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("K002"));
    }

    @Test
    void 목록은_canvasId가_필요하고_조회는_결과와_스냅샷을_돌려준다() throws Exception {
        when(summaryService.list(7L, 3L)).thenReturn(List.of(new SummaryListItem(31L, 11L, JobStatus.SUCCEEDED,
                LocalDate.of(2026, 3, 31), "세 줄로", List.of("a"), "SKT 영업이익 정리", 7L, "stela",
                LocalDateTime.of(2026, 12, 8, 10, 0))));
        when(summaryService.get(7L, 31L)).thenReturn(new SummaryResponse(31L, 3L, 11L, JobStatus.SUCCEEDED, null,
                LocalDate.of(2026, 3, 31), "세 줄로", List.of("a"), 7L, "web", 120L, LocalDateTime.of(2026, 12, 8, 10, 0),
                0, 0, List.of(Map.of("id", "a", "kind", "doc", "docId", "17")),
                List.of(), Map.of("schemaVersion", 1, "summary", Map.of("body", "본문"))));
        when(summaryService.get(7L, 32L)).thenThrow(new BusinessException(ErrorCode.CANVAS_ACCESS_DENIED));

        mvc.perform(get("/api/v1/summaries").param("canvasId", "3"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].title").value("SKT 영업이익 정리"))
                .andExpect(jsonPath("$.data[0].createdSource").value("stela"));
        mvc.perform(get("/api/v1/summaries"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("C001"));
        mvc.perform(get("/api/v1/summaries/31"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.evidenceCards[0].docId").value("17"))
                .andExpect(jsonPath("$.data.result.summary.body").value("본문"))
                .andExpect(jsonPath("$.data.asOfDate").value("2026-03-31"));
        mvc.perform(get("/api/v1/summaries/32"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("K001"));
    }

    private static MockHttpServletRequestBuilder start(String json) {
        return post("/api/v1/summaries").contentType(MediaType.APPLICATION_JSON).content(json);
    }
}
