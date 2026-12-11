package com.telescope.canvas.canvas.controller;

import com.telescope.canvas.canvas.dto.CanvasEventsRequest;
import com.telescope.canvas.canvas.dto.CanvasEventsResponse;
import com.telescope.canvas.canvas.dto.CanvasSummaryResponse;
import com.telescope.canvas.canvas.dto.TextConflict;
import com.telescope.canvas.canvas.entity.CanvasRole;
import com.telescope.canvas.canvas.service.CanvasEventService;
import com.telescope.canvas.canvas.service.CanvasService;
import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.auth.UnauthenticatedCurrentUserProvider;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.exception.GlobalExceptionHandler;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import java.time.LocalDateTime;
import java.util.Map;
import java.util.UUID;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** HTTP 상태와 응답 모양(ApiResponse, 에러 코드, 충돌 시 data)을 확인한다. 저장 규칙은 서비스 테스트에서 본다. */
class CanvasControllerTest {

    CanvasService canvasService = Mockito.mock(CanvasService.class);
    CanvasEventService eventService = Mockito.mock(CanvasEventService.class);

    MockMvc mvc(CurrentUserProvider user) {
        return MockMvcBuilders.standaloneSetup(new CanvasController(canvasService, eventService, user))
                .setControllerAdvice(new GlobalExceptionHandler())
                .build();
    }

    MockMvc loggedIn() {
        return mvc(() -> 7L);
    }

    @Test
    void 인증_구현이_붙기_전에는_401_A002() throws Exception {
        mvc(new UnauthenticatedCurrentUserProvider()).perform(get("/api/v1/canvases"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("A002"));
    }

    @Test
    void 이벤트_저장_성공은_lastSeq와_글_버전을_돌려준다() throws Exception {
        when(eventService.apply(eq(1L), eq(7L), any(CanvasEventsRequest.class), eq("web")))
                .thenReturn(new CanvasEventsResponse(42, "L2_workspace", Map.of()));

        loggedIn().perform(post("/api/v1/canvases/1/events").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"requestId\":\"" + UUID.randomUUID() + "\",\"events\":[{\"type\":\"move_card\"}]}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.lastSeq").value(42))
                .andExpect(jsonPath("$.data.firstChangedLayer").value("L2_workspace"))
                .andExpect(jsonPath("$.error").doesNotExist());
    }

    @Test
    void 글_충돌은_409_K003과_현재_글을_data에_담는다() throws Exception {
        UUID card = UUID.randomUUID();
        when(eventService.apply(eq(1L), eq(7L), any(CanvasEventsRequest.class), eq("web")))
                .thenThrow(new BusinessException(ErrorCode.CANVAS_TEXT_CONFLICT, "다른 사람이 먼저 글을 고쳤습니다.",
                        new TextConflict(card, "memo", "먼저 고친 글", 3)));

        loggedIn().perform(post("/api/v1/canvases/1/events").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"requestId\":\"" + UUID.randomUUID() + "\",\"events\":[{\"type\":\"set_card_memo\"}]}"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.code").value("K003"))
                .andExpect(jsonPath("$.data.targetId").value(card.toString()))
                .andExpect(jsonPath("$.data.text").value("먼저 고친 글"))
                .andExpect(jsonPath("$.data.version").value(3));
    }

    @Test
    void 이벤트를_보낸_곳은_헤더로_정하고_없으면_User_Agent로_stela를_알아본다() throws Exception {
        String body = "{\"requestId\":\"" + UUID.randomUUID() + "\",\"events\":[{\"type\":\"move_card\"}]}";
        when(eventService.apply(eq(1L), eq(7L), any(CanvasEventsRequest.class), any()))
                .thenReturn(new CanvasEventsResponse(42, null, Map.of()));

        loggedIn().perform(post("/api/v1/canvases/1/events").contentType(MediaType.APPLICATION_JSON).content(body)
                .header("X-Client-Source", "STELA")).andExpect(status().isOk());
        loggedIn().perform(post("/api/v1/canvases/1/events").contentType(MediaType.APPLICATION_JSON).content(body)
                .header("User-Agent", "stela/0.3.1")).andExpect(status().isOk());
        loggedIn().perform(post("/api/v1/canvases/1/events").contentType(MediaType.APPLICATION_JSON).content(body)
                .header("X-Client-Source", "bot").header("User-Agent", "stela/0.3.1")).andExpect(status().isOk());
        loggedIn().perform(post("/api/v1/canvases/1/events").contentType(MediaType.APPLICATION_JSON).content(body)
                .header("User-Agent", "Mozilla/5.0")).andExpect(status().isOk());

        Mockito.verify(eventService, Mockito.times(2)).apply(eq(1L), eq(7L), any(CanvasEventsRequest.class), eq("stela"));
        // 모르는 헤더 값은 User-Agent보다 앞서 web으로 본다(헤더가 있으면 헤더를 따른다), 브라우저도 web
        Mockito.verify(eventService, Mockito.times(2)).apply(eq(1L), eq(7L), any(CanvasEventsRequest.class), eq("web"));
    }

    @Test
    void 공유_변경도_같은_규칙으로_보낸_곳을_정한다() throws Exception {
        String body = "{\"members\":[{\"userId\":2,\"role\":\"view\"}]}";

        loggedIn().perform(put("/api/v1/canvases/1/shares")
                .contentType(MediaType.APPLICATION_JSON).content(body).header("User-Agent", "stela/0.3.1"))
                .andExpect(status().isOk());
        loggedIn().perform(put("/api/v1/canvases/1/shares")
                .contentType(MediaType.APPLICATION_JSON).content(body))
                .andExpect(status().isOk());

        Mockito.verify(canvasService).replaceShares(eq(1L), eq(7L), any(), eq("stela"));
        Mockito.verify(canvasService).replaceShares(eq(1L), eq(7L), any(), eq("web"));
    }

    @Test
    void 캔버스_만들기도_같은_규칙으로_만든_곳을_정한다() throws Exception {  // #570
        String body = "{\"name\":\"검토\",\"quarter\":\"2026년 1분기\"}";

        loggedIn().perform(post("/api/v1/canvases").contentType(MediaType.APPLICATION_JSON).content(body)
                .header("X-Client-Source", "stela")).andExpect(status().isCreated());
        loggedIn().perform(post("/api/v1/canvases").contentType(MediaType.APPLICATION_JSON).content(body))
                .andExpect(status().isCreated());

        Mockito.verify(canvasService).create(eq(7L), any(), eq("stela"));
        Mockito.verify(canvasService).create(eq(7L), any(), eq("web"));
    }

    @Test
    void requestId나_events가_없으면_400_C001() throws Exception {
        loggedIn().perform(post("/api/v1/canvases/1/events").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"events\":[]}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("C001"));
    }

    @Test
    void 분기가_YYYY년_N분기_형식이_아니면_400_C001() throws Exception {
        for (String quarter : new String[]{"2026 1분기", "2026년 5분기", "26년 1분기", "2026Q1"}) {
            loggedIn().perform(post("/api/v1/canvases").contentType(MediaType.APPLICATION_JSON)
                            .content("{\"name\":\"검토\",\"quarter\":\"" + quarter + "\"}"))
                    .andExpect(status().isBadRequest())
                    .andExpect(jsonPath("$.error.code").value("C001"));
        }
        Mockito.verifyNoInteractions(canvasService);
    }

    @Test
    void 분기_변경은_바꾼_캔버스_요약을_돌려주고_보낸_곳을_정한다() throws Exception {  // #616
        when(canvasService.changeQuarter(eq(1L), eq(7L), eq("2026년 2분기"), any()))
                .thenReturn(new CanvasSummaryResponse(1L, "검토", "2026년 2분기", null, CanvasRole.OWNER,
                        LocalDateTime.of(2026, 12, 8, 14, 2), null, 3, "web"));
        String body = "{\"quarter\":\"2026년 2분기\"}";

        loggedIn().perform(put("/api/v1/canvases/1/quarter").contentType(MediaType.APPLICATION_JSON).content(body))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.quarter").value("2026년 2분기"))
                .andExpect(jsonPath("$.data.myRole").value("owner"))
                .andExpect(jsonPath("$.error").doesNotExist());
        loggedIn().perform(put("/api/v1/canvases/1/quarter").contentType(MediaType.APPLICATION_JSON).content(body)
                .header("User-Agent", "stela/0.3.1")).andExpect(status().isOk());

        Mockito.verify(canvasService).changeQuarter(1L, 7L, "2026년 2분기", "web");
        Mockito.verify(canvasService).changeQuarter(1L, 7L, "2026년 2분기", "stela");
    }

    @Test
    void 이름_변경은_바꾼_캔버스_요약을_돌려주고_보낸_곳을_정한다() throws Exception {  // #930
        when(canvasService.rename(eq(1L), eq(7L), eq("새 이름"), any()))
                .thenReturn(new CanvasSummaryResponse(1L, "새 이름", "2026년 2분기", null, CanvasRole.EDIT,
                        LocalDateTime.of(2026, 12, 11, 14, 2), null, 3, "web"));
        String body = "{\"name\":\"새 이름\"}";

        loggedIn().perform(patch("/api/v1/canvases/1").contentType(MediaType.APPLICATION_JSON).content(body))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.name").value("새 이름"))
                .andExpect(jsonPath("$.data.myRole").value("edit"));
        loggedIn().perform(patch("/api/v1/canvases/1").contentType(MediaType.APPLICATION_JSON).content(body)
                .header("X-Client-Source", "stela")).andExpect(status().isOk());

        Mockito.verify(canvasService).rename(1L, 7L, "새 이름", "web");
        Mockito.verify(canvasService).rename(1L, 7L, "새 이름", "stela");
    }

    @Test
    void 이름이_없거나_200자를_넘으면_400_C001() throws Exception {  // #930
        for (String body : new String[]{"{}", "{\"name\":null}", "{\"name\":\"" + "가".repeat(201) + "\"}"}) {
            loggedIn().perform(patch("/api/v1/canvases/1").contentType(MediaType.APPLICATION_JSON).content(body))
                    .andExpect(status().isBadRequest())
                    .andExpect(jsonPath("$.error.code").value("C001"));
        }
        Mockito.verifyNoInteractions(canvasService);
    }

    @Test
    void 분기_변경도_YYYY년_N분기_형식이_아니면_400_C001() throws Exception {  // #616
        for (String body : new String[]{"{\"quarter\":\"2026-Q2\"}", "{\"quarter\":\"2026년 5분기\"}",
                "{\"quarter\":\" \"}", "{}"}) {
            loggedIn().perform(put("/api/v1/canvases/1/quarter").contentType(MediaType.APPLICATION_JSON).content(body))
                    .andExpect(status().isBadRequest())
                    .andExpect(jsonPath("$.error.code").value("C001"));
        }
        Mockito.verifyNoInteractions(canvasService);
    }

    @Test
    void 소유자가_아니면_분기_변경은_403_K002() throws Exception {  // #616
        when(canvasService.changeQuarter(eq(1L), eq(7L), any(), any()))
                .thenThrow(new BusinessException(ErrorCode.CANVAS_EDIT_DENIED));

        loggedIn().perform(put("/api/v1/canvases/1/quarter").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"quarter\":\"2026년 2분기\"}"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("K002"));
    }

    @Test
    void 권한이_없으면_403_K001() throws Exception {
        when(canvasService.open(1L, 7L)).thenThrow(new BusinessException(ErrorCode.CANVAS_ACCESS_DENIED));

        loggedIn().perform(get("/api/v1/canvases/1"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("K001"));
    }

    @Test
    void 삭제는_본문_없이_204() throws Exception {
        loggedIn().perform(delete("/api/v1/canvases/1"))
                .andExpect(status().isNoContent());
        Mockito.verify(canvasService).delete(1L, 7L);
    }
}
