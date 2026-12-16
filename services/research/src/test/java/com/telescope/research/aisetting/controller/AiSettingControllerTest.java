package com.telescope.research.aisetting.controller;

import com.telescope.common.auth.InternalApiKeyFilter;
import com.telescope.common.auth.JwtTokenProvider;
import com.telescope.common.auth.SecurityConfig;
import com.telescope.common.auth.SecurityContextCurrentUserProvider;
import com.telescope.common.config.ClockConfig;
import com.telescope.common.exception.GlobalExceptionHandler;
import com.telescope.research.aisetting.dto.AiKeyResponse;
import com.telescope.research.aisetting.dto.AiSettingResponse;
import com.telescope.research.aisetting.dto.AiSettingUpdateRequest;
import com.telescope.research.aisetting.service.AiSettingService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import java.time.LocalDateTime;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 관리자 AI 설정 API와 키 조회 내부 API(#986). 실제 보안 설정으로 권한을 보고 서비스는 목으로 둔다. */
@WebMvcTest(controllers = {AdminAiSettingController.class, InternalAiSettingController.class},
        properties = "app.internal-api-key=test-internal-key")
@Import({SecurityConfig.class, JwtTokenProvider.class, SecurityContextCurrentUserProvider.class, ClockConfig.class,
        GlobalExceptionHandler.class})
class AiSettingControllerTest {

    static final String KEY = "sk-ant-api03-SECRETSECRETSECRET9999";

    @Autowired MockMvc mvc;
    @Autowired JwtTokenProvider tokens;
    @MockitoBean AiSettingService service;

    String token(String role) {
        return "Bearer " + tokens.issue(1L, role).accessToken();
    }

    static AiSettingResponse admin() {
        return new AiSettingResponse("admin", 3L, "anthropic", "claude-sonnet-5-5", Map.of("report", "claude-opus-5-5"),
                new AiSettingResponse.KeyInfo("9999", 1L, LocalDateTime.of(2026, 12, 16, 10, 0)), 1L,
                LocalDateTime.of(2026, 12, 16, 10, 0), true);
    }

    @Test
    void 관리자만_설정을_보고_바꾼다() throws Exception {
        when(service.current()).thenReturn(admin());

        mvc.perform(get("/api/v1/admin/ai-settings").header(HttpHeaders.AUTHORIZATION, token("ADMIN")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.source").value("admin"))
                .andExpect(jsonPath("$.data.apiKey.last4").value("9999"));
        mvc.perform(get("/api/v1/admin/ai-settings").header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isForbidden());
        mvc.perform(put("/api/v1/admin/ai-settings").header(HttpHeaders.AUTHORIZATION, token("USER"))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"provider\":\"anthropic\",\"defaultModel\":\"m\",\"apiKey\":\"" + KEY + "\",\"password\":\"p\"}"))
                .andExpect(status().isForbidden());
        verify(service, never()).update(any(), any());
    }

    @Test
    void 저장_응답에는_키_원문이_없다() throws Exception {
        when(service.update(eq(1L), any(AiSettingUpdateRequest.class))).thenReturn(admin());

        String body = mvc.perform(put("/api/v1/admin/ai-settings").header(HttpHeaders.AUTHORIZATION, token("ADMIN"))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"provider\":\"anthropic\",\"defaultModel\":\"claude-sonnet-5-5\",\"apiKey\":\"" + KEY
                                + "\",\"password\":\"p\"}"))
                .andExpect(status().isOk())
                .andReturn().getResponse().getContentAsString();
        assertThat(body).doesNotContain(KEY);
    }

    @Test
    void 모델_이름_형식이_틀리면_400() throws Exception {
        mvc.perform(put("/api/v1/admin/ai-settings").header(HttpHeaders.AUTHORIZATION, token("ADMIN"))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"provider\":\"anthropic\",\"defaultModel\":\"bad model!\"}"))
                .andExpect(status().isBadRequest());
    }

    @Test
    void 끄기는_POST_disable로_받는다() throws Exception {
        when(service.disable(eq(1L), any())).thenReturn(new AiSettingResponse("env", null, null, null, Map.of(), null, null, null, true));

        mvc.perform(post("/api/v1/admin/ai-settings/disable").header(HttpHeaders.AUTHORIZATION, token("ADMIN"))
                        .contentType(MediaType.APPLICATION_JSON).content("{\"password\":\"p\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.source").value("env"));
    }

    @Test
    void 키_조회_내부_API는_내부_키가_있어야_하고_캐시하지_않게_한다() throws Exception {
        when(service.keyFor(eq(3L), anyString())).thenReturn(new AiKeyResponse("anthropic", KEY));

        mvc.perform(get("/internal/v1/ai-settings/3/key"))
                .andExpect(status().isUnauthorized());
        mvc.perform(get("/internal/v1/ai-settings/3/key").header(HttpHeaders.AUTHORIZATION, token("ADMIN")))
                .andExpect(status().isUnauthorized());   // 관리자 토큰으로도 꺼낼 수 없다
        mvc.perform(get("/internal/v1/ai-settings/3/key").header(InternalApiKeyFilter.HEADER, "test-internal-key"))
                .andExpect(status().isOk())
                .andExpect(header().string(HttpHeaders.CACHE_CONTROL, "no-store"))
                .andExpect(jsonPath("$.data.provider").value("anthropic"))
                .andExpect(jsonPath("$.data.apiKey").value(KEY));
    }
}
