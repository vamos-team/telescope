package com.telescope.research.news.controller;

import com.telescope.common.auth.JwtTokenProvider;
import com.telescope.common.auth.SecurityConfig;
import com.telescope.common.auth.SecurityContextCurrentUserProvider;
import com.telescope.common.config.ClockConfig;
import com.telescope.common.exception.GlobalExceptionHandler;
import com.telescope.research.news.dto.NewsLiveSearchResponse;
import com.telescope.research.news.dto.NewsPinResponse;
import com.telescope.research.news.service.NewsLiveService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import java.util.List;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 뉴스 실시간 검색 API(#686). 실제 보안 설정(JWT)으로 확인하고 서비스는 목으로 둔다. */
@WebMvcTest(controllers = NewsLiveController.class)
@Import({SecurityConfig.class, JwtTokenProvider.class, SecurityContextCurrentUserProvider.class, ClockConfig.class,
        GlobalExceptionHandler.class})
class NewsLiveControllerTest {

    @Autowired MockMvc mvc;
    @Autowired JwtTokenProvider tokens;
    @MockitoBean NewsLiveService service;

    String user() {
        return "Bearer " + tokens.issue(7L, "USER").accessToken();
    }

    @Test
    void 로그인한_사용자는_찾고_고를_수_있고_로그인하지_않으면_401이다() throws Exception {
        when(service.search(7L, "KT", "요금", null)).thenReturn(new NewsLiveSearchResponse("KT", List.of()));
        when(service.search(7L, "KT", "유심 해킹", "sim")).thenReturn(new NewsLiveSearchResponse("KT", List.of()));
        when(service.pin(eq(7L), any())).thenReturn(new NewsPinResponse("news:0123456789abcdef", "안내"));

        mvc.perform(get("/api/v1/news/live").param("company", "KT").param("q", "요금").header(HttpHeaders.AUTHORIZATION, user()))
                .andExpect(status().isOk()).andExpect(jsonPath("$.data.items").isArray());
        mvc.perform(get("/api/v1/news/live").param("company", "KT").param("q", "유심 해킹").param("sort", "sim")
                        .header(HttpHeaders.AUTHORIZATION, user()))
                .andExpect(status().isOk()).andExpect(jsonPath("$.data.items").isArray());  // 관련도순(#733)
        mvc.perform(post("/api/v1/news/live/pins").header(HttpHeaders.AUTHORIZATION, user())
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"company\":\"KT\",\"query\":\"요금\",\"item\":{\"originallink\":\"https://n/1\"}}"))
                .andExpect(status().isAccepted()).andExpect(jsonPath("$.data.articleId").value("news:0123456789abcdef"));
        mvc.perform(get("/api/v1/news/live").param("company", "KT").param("q", "요금")).andExpect(status().isUnauthorized());
        // 회사 미지정 자동 호출(#734 B안): company 없이 q만 보내도 서버가 회사를 판정한다
        when(service.search(7L, null, "SKT 유심", null)).thenReturn(new NewsLiveSearchResponse("SKT", List.of()));
        mvc.perform(get("/api/v1/news/live").param("q", "SKT 유심").header(HttpHeaders.AUTHORIZATION, user()))
                .andExpect(status().isOk()).andExpect(jsonPath("$.data.company").value("SKT"));
    }

    @Test
    void 고르기_본문에_기사가_없으면_400이다() throws Exception {
        mvc.perform(post("/api/v1/news/live/pins").header(HttpHeaders.AUTHORIZATION, user())
                        .contentType(MediaType.APPLICATION_JSON).content("{\"company\":\"KT\",\"item\":{}}"))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.error.code").value("C001"));
    }
}
