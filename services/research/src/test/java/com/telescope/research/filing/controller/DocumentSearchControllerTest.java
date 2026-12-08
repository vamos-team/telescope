package com.telescope.research.filing.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.exception.GlobalExceptionHandler;
import com.telescope.research.document.controller.DocumentController;
import com.telescope.research.document.service.DocumentService;
import com.telescope.research.document.service.DocumentUnitService;
import com.telescope.research.document.service.NewsDocumentService;
import com.telescope.research.document.service.PublicDocumentListService;
import com.telescope.research.filing.dto.DocumentSearchQuery;
import com.telescope.research.filing.dto.DocumentSearchResponse;
import com.telescope.research.filing.service.DocumentSearchService;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import java.time.LocalDate;
import java.util.List;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 공용 문서 내용 검색의 요청 형식과 응답(#539). 문서 조회 경로({@code /documents/{id}})와 함께 띄워 경로가 겹치지 않는지도 본다. */
class DocumentSearchControllerTest {

    DocumentSearchService service = Mockito.mock(DocumentSearchService.class);
    DocumentService documentService = Mockito.mock(DocumentService.class);
    CurrentUserProvider user = () -> 7L;
    MockMvc mvc = MockMvcBuilders.standaloneSetup(new DocumentSearchController(service),
                    new DocumentController(documentService, Mockito.mock(PublicDocumentListService.class),
                            Mockito.mock(NewsDocumentService.class), Mockito.mock(DocumentUnitService.class), user))
            .setControllerAdvice(new GlobalExceptionHandler())
            .build();

    @Test
    void 질문으로_찾은_조각을_돌려주고_문서_조회_경로로_가지_않는다() throws Exception {
        when(service.search(any())).thenReturn(new DocumentSearchResponse(LocalDate.of(2026, 12, 7), List.of(
                new DocumentSearchResponse.Hit(41L, 88L, "ir:00159023:2025Q4", "SKT", "IR", "2025Q4",
                        LocalDate.of(2026, 2, 5), "p3", 3, null, List.of("t1"), "해킹 대응 비용", 0.82)), 0));

        mvc.perform(get("/api/v1/documents/search").param("q", "해킹 비용").param("limit", "5").param("corpCode", "SKT"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.hits[0].documentId").value(41))
                .andExpect(jsonPath("$.data.hits[0].unitId").value("p3"))
                .andExpect(jsonPath("$.data.asOfDate").value("2026-12-07"));
        verify(service).search(new DocumentSearchQuery("해킹 비용", 5, "SKT"));
        verifyNoInteractions(documentService);
    }

    @Test
    void 문장이_없거나_길거나_limit이_범위_밖이면_400_C001() throws Exception {
        mvc.perform(get("/api/v1/documents/search")).andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("C001"));
        mvc.perform(get("/api/v1/documents/search").param("q", "가".repeat(201))).andExpect(status().isBadRequest());
        mvc.perform(get("/api/v1/documents/search").param("q", "   ")).andExpect(status().isBadRequest());
        mvc.perform(get("/api/v1/documents/search").param("q", "a").param("limit", "0")).andExpect(status().isBadRequest());
        mvc.perform(get("/api/v1/documents/search").param("q", "a").param("limit", "51")).andExpect(status().isBadRequest());
        verify(service, never()).search(any());
    }

    @Test
    void 앞뒤_공백을_지우면_200자인_질문은_받는다() throws Exception {
        when(service.search(any())).thenReturn(new DocumentSearchResponse(LocalDate.of(2026, 12, 7), List.of(), 0));
        mvc.perform(get("/api/v1/documents/search").param("q", "  " + "가".repeat(200) + "  "))
                .andExpect(status().isOk());
        verify(service).search(new DocumentSearchQuery("가".repeat(200), null, null));
    }

    @Test
    void 활성_판이_없으면_F002() throws Exception {
        when(service.search(any())).thenThrow(new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE));
        mvc.perform(get("/api/v1/documents/search").param("q", "해킹"))
                .andExpect(jsonPath("$.error.code").value("F002"));
    }
}
