package com.telescope.research.company.controller;

import com.telescope.common.auth.JwtTokenProvider;
import com.telescope.common.auth.SecurityConfig;
import com.telescope.common.auth.SecurityContextCurrentUserProvider;
import com.telescope.common.config.ClockConfig;
import com.telescope.common.exception.GlobalExceptionHandler;
import com.telescope.research.company.TestCompanies;
import com.telescope.research.company.service.CompanyCatalog;
import com.telescope.research.company.service.CompanyInfo;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpHeaders;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import java.util.ArrayList;
import java.util.List;

import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 대상 회사 조회 API(#899). 로그인한 사용자가 켜진 회사를 순서대로 본다. */
@WebMvcTest(controllers = CompanyController.class)
@Import({SecurityConfig.class, JwtTokenProvider.class, SecurityContextCurrentUserProvider.class, ClockConfig.class,
        GlobalExceptionHandler.class})
class CompanyControllerTest {

    @Autowired MockMvc mvc;
    @Autowired JwtTokenProvider tokens;
    @MockitoBean CompanyCatalog catalog;

    @Test
    void 로그인한_사용자는_켜진_회사를_순서대로_본다() throws Exception {
        List<CompanyInfo> companies = new ArrayList<>(TestCompanies.SEED);
        companies.add(new CompanyInfo("00000001", "OFF", "꺼진회사", null, List.of(), false));
        when(catalog.enabled()).thenReturn(CompanyCatalog.of(companies).enabled());

        mvc.perform(get("/api/v1/companies").header(HttpHeaders.AUTHORIZATION, "Bearer " + tokens.issue(7L, "USER").accessToken()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.length()").value(4))
                .andExpect(jsonPath("$.data[0].shortName").value("SKT"))
                .andExpect(jsonPath("$.data[0].name").value("SK텔레콤"))
                .andExpect(jsonPath("$.data[0].stockCode").value("017670"))
                .andExpect(jsonPath("$.data[0].listed").value(true))
                .andExpect(jsonPath("$.data[3].shortName").value("SKB"))
                .andExpect(jsonPath("$.data[3].stockCode").doesNotExist())
                .andExpect(jsonPath("$.data[3].listed").value(false))
                .andExpect(jsonPath("$.data[0].corpCode").doesNotExist());
    }

    @Test
    void 토큰이_없으면_401() throws Exception {
        mvc.perform(get("/api/v1/companies")).andExpect(status().isUnauthorized());
    }
}
