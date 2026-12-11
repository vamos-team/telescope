package com.telescope.research.company.controller;

import com.telescope.common.auth.JwtTokenProvider;
import com.telescope.common.auth.SecurityConfig;
import com.telescope.common.auth.SecurityContextCurrentUserProvider;
import com.telescope.common.config.ClockConfig;
import com.telescope.common.exception.GlobalExceptionHandler;
import com.telescope.research.company.TestCompanies;
import com.telescope.research.company.dto.CompanyAdminResponse;
import com.telescope.research.company.dto.CompanyCreateRequest;
import com.telescope.research.company.dto.CompanyCreatedResponse;
import com.telescope.research.company.dto.CompanyIrLinkRequest;
import com.telescope.research.company.dto.CompanyIrLinkResponse;
import com.telescope.research.company.dto.CompanyUpdateRequest;
import com.telescope.research.company.service.CompanyAdminService;
import com.telescope.research.company.service.CompanyCatalog;
import com.telescope.research.company.service.CompanyIrLinkService;
import com.telescope.research.company.service.CompanyInfo;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import java.util.ArrayList;
import java.util.List;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 대상 회사 조회(#899)와 관리자 추가·수정·끄기(#902) API. 실제 보안 설정으로 권한을 보고 서비스는 목으로 둔다. */
@WebMvcTest(controllers = CompanyController.class)
@Import({SecurityConfig.class, JwtTokenProvider.class, SecurityContextCurrentUserProvider.class, ClockConfig.class,
        GlobalExceptionHandler.class})
class CompanyControllerTest {

    @Autowired MockMvc mvc;
    @Autowired JwtTokenProvider tokens;
    @MockitoBean CompanyCatalog catalog;
    @MockitoBean CompanyAdminService admin;
    @MockitoBean CompanyIrLinkService irLinks;

    String token(String role) {
        return "Bearer " + tokens.issue(1L, role).accessToken();
    }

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
                .andExpect(jsonPath("$.data[0].corpCode").doesNotExist())
                .andExpect(jsonPath("$.data[0].industry").value("TELECOM"))
                .andExpect(jsonPath("$.data[0].industryName").value("통신"));
    }

    @Test
    void 로그인한_사용자는_고를_수_있는_업종_목록을_본다() throws Exception {
        // 처음 목록은 통신 하나다(#917). 관리자 화면 선택 상자가 이 목록을 쓴다
        mvc.perform(get("/api/v1/companies/industries").header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.length()").value(1))
                .andExpect(jsonPath("$.data[0].code").value("TELECOM"))
                .andExpect(jsonPath("$.data[0].name").value("통신"));
        mvc.perform(get("/api/v1/companies/industries")).andExpect(status().isUnauthorized());
    }

    @Test
    void 토큰이_없으면_401() throws Exception {
        mvc.perform(get("/api/v1/companies")).andExpect(status().isUnauthorized());
    }

    @Test
    void 관리자는_꺼진_회사까지_관리용_목록으로_본다() throws Exception {
        when(admin.listAll()).thenReturn(List.of(new CompanyAdminResponse("00243988", "SKB", "SK브로드밴드", null, false,
                List.of("sk브로드밴드"), List.of("SK브로드밴드"), "TELECOM", "통신", false, 4, null, 1L)));

        mvc.perform(get("/api/v1/companies").param("all", "true").header(HttpHeaders.AUTHORIZATION, token("ADMIN")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].corpCode").value("00243988"))
                .andExpect(jsonPath("$.data[0].enabled").value(false))
                .andExpect(jsonPath("$.data[0].newsQueries[0]").value("SK브로드밴드"))
                .andExpect(jsonPath("$.data[0].industry").value("TELECOM"))
                .andExpect(jsonPath("$.data[0].industryName").value("통신"));
    }

    @Test
    void 관리자는_회사를_추가하고_안내를_받는다() throws Exception {
        CompanyAdminResponse c = new CompanyAdminResponse("00126380", "삼성전자", "삼성전자", "005930", true, List.of(),
                List.of(), "TELECOM", "통신", true, 5, null, 1L);
        when(admin.create(eq(1L), any())).thenReturn(new CompanyCreatedResponse(c, CompanyAdminService.ADD_NOTICE));

        mvc.perform(post("/api/v1/companies").header(HttpHeaders.AUTHORIZATION, token("ADMIN"))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"corpCode\":\"00126380\",\"shortName\":\"삼성전자\",\"name\":\"삼성전자\",\"stockCode\":\"005930\"}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.data.company.corpCode").value("00126380"))
                .andExpect(jsonPath("$.data.notice").value(CompanyAdminService.ADD_NOTICE));
        verify(admin).create(eq(1L), eq(new CompanyCreateRequest("00126380", "삼성전자", "삼성전자", "005930", null, null)));
    }

    @Test
    void 관리자는_고유번호로_회사를_고친다() throws Exception {
        when(admin.update(eq(1L), eq("00243988"), any())).thenReturn(new CompanyAdminResponse("00243988", "SKB",
                "SK브로드밴드", null, false, List.of(), List.of(), "TELECOM", "통신", false, 4, null, 1L));

        mvc.perform(patch("/api/v1/companies/00243988").header(HttpHeaders.AUTHORIZATION, token("ADMIN"))
                        .contentType(MediaType.APPLICATION_JSON).content("{\"enabled\":false,\"industry\":\"TELECOM\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.enabled").value(false));
        verify(admin).update(eq(1L), eq("00243988"), eq(new CompanyUpdateRequest(null, null, null, null, false, null, "TELECOM")));
    }

    @Test
    void 관리자는_회사_IR_링크를_보고_추가하고_고치고_지운다() throws Exception {
        CompanyIrLinkResponse link = new CompanyIrLinkResponse("2025Q3", "https://ir.example.com/q3.pdf",
                java.time.LocalDate.of(2025, 11, 5), null, 1L);
        when(irLinks.list("00190321")).thenReturn(List.of(link));
        when(irLinks.create(eq(1L), eq("00190321"), any())).thenReturn(link);
        when(irLinks.update(eq(1L), eq("00190321"), eq("2025Q3"), any())).thenReturn(link);

        mvc.perform(get("/api/v1/companies/00190321/ir-links").header(HttpHeaders.AUTHORIZATION, token("ADMIN")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].fiscalPeriod").value("2025Q3"))
                .andExpect(jsonPath("$.data[0].publishedDate").value("2025-11-05"));
        mvc.perform(post("/api/v1/companies/00190321/ir-links").header(HttpHeaders.AUTHORIZATION, token("ADMIN"))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"fiscalPeriod\":\"2025Q3\",\"url\":\"https://ir.example.com/q3.pdf\",\"publishedDate\":\"2025-11-05\"}"))
                .andExpect(status().isCreated());
        verify(irLinks).create(eq(1L), eq("00190321"),
                eq(new CompanyIrLinkRequest("2025Q3", "https://ir.example.com/q3.pdf", "2025-11-05")));
        mvc.perform(patch("/api/v1/companies/00190321/ir-links/2025Q3").header(HttpHeaders.AUTHORIZATION, token("ADMIN"))
                        .contentType(MediaType.APPLICATION_JSON).content("{\"publishedDate\":\"2025-11-06\"}"))
                .andExpect(status().isOk());
        mvc.perform(delete("/api/v1/companies/00190321/ir-links/2025Q3").header(HttpHeaders.AUTHORIZATION, token("ADMIN")))
                .andExpect(status().isOk());
        verify(irLinks).delete("00190321", "2025Q3");
    }

    @Test
    void 관리자가_아니면_IR_링크_관리는_403() throws Exception {
        mvc.perform(get("/api/v1/companies/00190321/ir-links").header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isForbidden());
        mvc.perform(delete("/api/v1/companies/00190321/ir-links/2025Q3").header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isForbidden());
        verifyNoInteractions(irLinks);
    }

    @Test
    void 관리자가_아니면_관리용_목록_추가_수정은_403_A004() throws Exception {
        mvc.perform(get("/api/v1/companies").param("all", "true").header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isForbidden()).andExpect(jsonPath("$.error.code").value("A004"));
        mvc.perform(post("/api/v1/companies").header(HttpHeaders.AUTHORIZATION, token("USER"))
                        .contentType(MediaType.APPLICATION_JSON).content("{}"))
                .andExpect(status().isForbidden());
        mvc.perform(patch("/api/v1/companies/00243988").header(HttpHeaders.AUTHORIZATION, token("USER"))
                        .contentType(MediaType.APPLICATION_JSON).content("{}"))
                .andExpect(status().isForbidden());
        verifyNoInteractions(admin);
    }
}
