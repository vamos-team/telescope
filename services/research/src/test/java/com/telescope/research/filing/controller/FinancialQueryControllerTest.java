package com.telescope.research.filing.controller;

import com.telescope.common.auth.JwtTokenProvider;
import com.telescope.common.auth.SecurityConfig;
import com.telescope.common.auth.SecurityContextCurrentUserProvider;
import com.telescope.common.config.ClockConfig;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.exception.GlobalExceptionHandler;
import com.telescope.research.company.TestCompanies;
import com.telescope.research.analysis.dto.AnalysisChartScope;
import com.telescope.research.analysis.service.AnalysisService;
import com.telescope.research.dashboard.controller.DashboardController;
import com.telescope.research.dashboard.dto.ChartRequest;
import com.telescope.research.dashboard.dto.ChartSpecResponse;
import com.telescope.research.dashboard.dto.DashboardResponse;
import com.telescope.research.dashboard.service.DashboardService;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.filing.dto.FilingDocumentTable;
import com.telescope.research.filing.dto.FilingNoteQuery;
import com.telescope.research.filing.dto.FilingNoteTable;
import com.telescope.research.filing.dto.FilingTableResponse;
import com.telescope.research.filing.dto.TableGoneResponse;
import com.telescope.research.filing.service.FilingService;
import com.telescope.research.infra.retrieval.RetrievalClient;
import com.telescope.research.infra.retrieval.RetrievalVersion;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpHeaders;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import tools.jackson.databind.json.JsonMapper;

import java.time.LocalDate;
import java.util.List;
import java.util.Optional;

import static com.telescope.research.infra.retrieval.RetrievalFixtures.*;
import static org.hamcrest.Matchers.nullValue;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import org.springframework.http.MediaType;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

/** 실제 서비스와 JWT 필터를 거쳐, 화면용 응답과 조회 판 선택을 확인한다. */
@WebMvcTest(controllers = {FilingController.class, DashboardController.class})
@Import({FilingService.class, DashboardService.class, TestCompanies.Config.class, SecurityConfig.class, JwtTokenProvider.class,
        SecurityContextCurrentUserProvider.class, ClockConfig.class, GlobalExceptionHandler.class})
class FinancialQueryControllerTest {
    @Autowired MockMvc mvc;
    @Autowired JwtTokenProvider tokens;
    @MockitoBean DataSyncService dataSync;
    @MockitoBean RetrievalClient retrieval;
    @MockitoBean AnalysisService analyses;
    private final JsonMapper json = JsonMapper.builder().build();

    private String token(String role) {
        return "Bearer " + tokens.issue(7L, role).accessToken();
    }

    private void activeVersion() {
        DataVersion version = mock(DataVersion.class);
        when(version.getId()).thenReturn(VERSION.id());
        when(version.getFilePath()).thenReturn(VERSION.duckdbPath());
        when(dataSync.activeVersion()).thenReturn(Optional.of(version));
    }

    @ParameterizedTest
    @ValueSource(strings = {"USER", "ADMIN"})
    void 로그인한_사용자는_표의_음수와_null셀을_원형대로_받는다(String role) throws Exception {
        activeVersion();
        when(retrieval.table(VERSION, TABLE_ID)).thenReturn(json.readValue(TABLE, FilingTableResponse.class));
        mvc.perform(get("/api/v1/filings/tables/{id}", TABLE_ID).header(HttpHeaders.AUTHORIZATION, token(role)))
                .andExpect(status().isOk()).andExpect(jsonPath("$.error").value(nullValue()))
                .andExpect(jsonPath("$.data.tableId").value(TABLE_ID))
                .andExpect(jsonPath("$.data.rows[0].values[0]").value(-123456789.125))
                .andExpect(jsonPath("$.data.rows[0].values[1]").value(nullValue()))
                .andExpect(jsonPath("$.data.rows[0].acodes[1]").value(nullValue()))
                .andExpect(jsonPath("$.data.rows[0].negated").value(true))
                .andExpect(jsonPath("$.data.dataset.dataVersionId").value(3))
                .andExpect(jsonPath("$.data.data").doesNotExist());
        verify(dataSync, times(1)).activeVersion();
    }

    @ParameterizedTest
    @ValueSource(strings = {"/api/v1/filings/tables/20260318000001:D210000", "/api/v1/filings/search?q=자산", "/api/v1/dashboard"})
    void 토큰이_없으면_조회하지_않는다(String path) throws Exception {
        mvc.perform(get(path)).andExpect(status().isUnauthorized());
        verifyNoInteractions(dataSync, retrieval);
    }

    @Test
    void 검색결과는_화면의_data목록이고_빈_결과도_정상이다() throws Exception {
        activeVersion();
        when(retrieval.search(VERSION, "자산")).thenReturn(List.of());
        mvc.perform(get("/api/v1/filings/search").param("q", " 자산 ")
                        .header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isOk()).andExpect(jsonPath("$.data").isArray())
                .andExpect(jsonPath("$.data").isEmpty());
        verify(dataSync, times(1)).activeVersion();
        verify(retrieval).search(VERSION, "자산");
    }

    @ParameterizedTest
    @ValueSource(strings = {"/api/v1/filings/search", "/api/v1/filings/search?q=",
            "/api/v1/dashboard?from=2025Q5", "/api/v1/dashboard?from=2025Q4&to=2025Q1",
            "/api/v1/dashboard?from=2026&to=2025", "/api/v1/dashboard?companies=SKT,,KT",
            "/api/v1/dashboard?metrics=", "/api/v1/filings/tables",
            "/api/v1/filings/tables?rceptNo=2026031800000&noteNo=12&basis=연결",
            "/api/v1/filings/tables?rceptNo=20260318000001&noteNo=12.&basis=연결",
            "/api/v1/filings/tables?rceptNo=20260318000001&noteNo=12"})
    void 잘못된_검색어나_기간이나_빈_필터는_400이다(String path) throws Exception {
        mvc.perform(get(path).header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.error.code").value("C001"));
        verifyNoInteractions(dataSync, retrieval);
    }

    @Test
    void 주석_번호로_표를_찾고_없으면_빈_목록이다() throws Exception {
        activeVersion();
        when(retrieval.noteTables(VERSION, new FilingNoteQuery("20260318000001", "15-1", "연결")))
                .thenReturn(List.of(new FilingNoteTable("20260318000001:D822100", "유형자산", "15-1", "연결", "xbrl", null)));
        mvc.perform(get("/api/v1/filings/tables").param("rceptNo", "20260318000001").param("noteNo", "15-1").param("basis", "연결")
                        .header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isOk()).andExpect(jsonPath("$.data[0].tableId").value("20260318000001:D822100"));
        mvc.perform(get("/api/v1/filings/tables").param("rceptNo", "20260318000001").param("noteNo", "99").param("basis", "별도")
                        .header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isOk()).andExpect(jsonPath("$.data").isArray()).andExpect(jsonPath("$.data").isEmpty());
    }

    @Test
    void 원문_표는_번호의_샵을_인코딩해_열고_형식이_틀리면_404다() throws Exception {
        activeVersion();
        String id = "dart:20251114000001#t12";
        when(retrieval.documentTable(VERSION, id)).thenReturn(
                new FilingDocumentTable(id, "유형자산", "백만원", "code", List.of(List.of("구분", "2025")), null));
        mvc.perform(get("/api/v1/filings/document-tables/{id}", id).header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isOk()).andExpect(jsonPath("$.data.rows[0][1]").value("2025"));
        mvc.perform(get("/api/v1/filings/document-tables/{id}", TABLE_ID).header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isNotFound());
    }

    @Test
    void 검색어_상한은_200자다() throws Exception {
        mvc.perform(get("/api/v1/filings/search").param("q", "가".repeat(201))
                        .header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isBadRequest());
        verifyNoInteractions(dataSync, retrieval);
    }

    @Test
    void 공백뿐인_검색어는_400이다() throws Exception {
        mvc.perform(get("/api/v1/filings/search").param("q", "   ")
                        .header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isBadRequest());
        verifyNoInteractions(dataSync, retrieval);
    }

    @Test
    void 표번호가_틀리면_404이고_조회하지_않는다() throws Exception {
        mvc.perform(get("/api/v1/filings/tables/bad-id").header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isNotFound()).andExpect(jsonPath("$.error.code").value("C002"));
        verifyNoInteractions(dataSync, retrieval);
    }

    @Test
    void 기본_대시보드는_3사를_요청하고_원본계산과_누락사유를_보존한다() throws Exception {
        activeVersion();
        when(retrieval.metrics(VERSION, List.of("SKT", "KT", "LGU+"), null, null, null))
                .thenReturn(json.readValue(METRICS, DashboardResponse.class));
        mvc.perform(get("/api/v1/dashboard").header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isOk()).andExpect(jsonPath("$.data.values[0].value").value(4328672000000L))
                .andExpect(jsonPath("$.data.values[0].tableId").value(nullValue()))
                .andExpect(jsonPath("$.data.values[0].derived.inputs.length()").value(2))
                .andExpect(jsonPath("$.data.missing[0].reason").value("not_in_xbrl"));
        verify(dataSync, times(1)).activeVersion();
        verify(retrieval).metrics(VERSION, List.of("SKT", "KT", "LGU+"), null, null, null);
    }

    @Test
    void CSV는_공백과_중복을_정리하고_명시한_회사와_기간을_그대로_보낸다() throws Exception {
        activeVersion();
        when(retrieval.metrics(any(), anyList(), any(), any(), any()))
                .thenReturn(json.readValue(METRICS, DashboardResponse.class));
        mvc.perform(get("/api/v1/dashboard").param("companies", " SK브로드밴드, KT,KT ")
                        .param("metrics", "rev, op").param("from", "2025Q1").param("to", "2025")
                        .param("dataVersionId", "999").param("duckdbPath", "caller-path")
                        .header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isOk());
        verify(retrieval).metrics(VERSION, List.of("SK브로드밴드", "KT"), List.of("rev", "op"), "2025Q1", "2025");
        verify(dataSync, times(1)).activeVersion();
    }

    @ParameterizedTest
    @ValueSource(strings = {"/api/v1/filings/tables/20260318000001:D210000", "/api/v1/filings/search?q=자산", "/api/v1/dashboard"})
    void 활성판이_없으면_빈_성공_대신_503이다(String path) throws Exception {
        when(dataSync.activeVersion()).thenReturn(Optional.empty());
        mvc.perform(get(path).header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isServiceUnavailable()).andExpect(jsonPath("$.error.code").value("F002"));
        verifyNoInteractions(retrieval);
    }

    @Test
    void 정정된_표의_410은_대체표가_없어도_대상표를_알려준다() throws Exception {
        activeVersion();
        when(retrieval.table(VERSION, TABLE_ID)).thenThrow(new BusinessException(ErrorCode.FILING_TABLE_GONE,
                ErrorCode.FILING_TABLE_GONE.getMessage(), new TableGoneResponse(TABLE_ID, null)));
        mvc.perform(get("/api/v1/filings/tables/{id}", TABLE_ID).header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isGone()).andExpect(jsonPath("$.error.code").value("F001"))
                .andExpect(jsonPath("$.data.tableId").value(TABLE_ID))
                .andExpect(jsonPath("$.data.supersededBy").value(nullValue()));
    }

    @Test
    void 차트는_활성판으로_기본값을_채워_중계하고_스펙을_camelCase로_돌려준다() throws Exception {
        activeVersion();
        ChartRequest expected = new ChartRequest("perf_combo", "SKT", "y", "consolidated", "eok");
        when(retrieval.chart(VERSION, null, expected)).thenReturn(json.readValue(CHART, ChartSpecResponse.class));
        mvc.perform(post("/api/v1/dashboard/charts").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"kind\":\"perf_combo\",\"company\":\"SKT\",\"period\":\"\"}")
                        .header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.specVersion").value(1))
                .andExpect(jsonPath("$.data.chartType").value("combo"))
                .andExpect(jsonPath("$.data.unitLabel").value("억원"))
                .andExpect(jsonPath("$.data.series[0].points[0].value").value(nullValue()))
                .andExpect(jsonPath("$.data.series[0].points[1].value").value(170992.13))
                .andExpect(jsonPath("$.data.series[0].points[1].publishedDate").value("2026-03-18"))
                .andExpect(jsonPath("$.data.series[0].points[1].citesComplete").value(false))
                .andExpect(jsonPath("$.data.referenceLines[0].label").value("100%"))
                .andExpect(jsonPath("$.data.missingCount").value(1))
                .andExpect(jsonPath("$.data.dataset.dataVersionId").value(3))
                .andExpect(jsonPath("$.data.companyGiven").doesNotExist());
        verify(dataSync, times(1)).activeVersion();
        verify(retrieval).chart(VERSION, null, expected);
    }

    @Test
    void 동종사_순위는_회사없이_부를_수_있다() throws Exception {
        activeVersion();
        when(retrieval.chart(any(), any(), any())).thenReturn(json.readValue(CHART, ChartSpecResponse.class));
        mvc.perform(post("/api/v1/dashboard/charts").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"kind\":\"peer_opm\",\"period\":\"q\"}")
                        .header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isOk());
        verify(retrieval).chart(VERSION, null, new ChartRequest("peer_opm", null, "q", "consolidated", "eok"));
    }

    @Test
    void 전년_대비_증감_표_yoy_heat도_중계한다() throws Exception {
        activeVersion();
        when(retrieval.chart(any(), any(), any())).thenReturn(json.readValue(CHART, ChartSpecResponse.class));
        mvc.perform(post("/api/v1/dashboard/charts").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"kind\":\"yoy_heat\",\"company\":\"KT\"}")
                        .header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isOk());
        verify(retrieval).chart(VERSION, null, new ChartRequest("yoy_heat", "KT", "y", "consolidated", "eok"));
    }

    @ParameterizedTest
    @ValueSource(strings = {"{}", "{\"kind\":\"waterfall\",\"company\":\"SKT\"}", "{\"kind\":\"kpis\"}",
            "{\"kind\":\"kpis\",\"company\":\"SK브로드밴드\"}", "{\"kind\":\"kpis\",\"company\":\"SKT\",\"period\":\"m\"}",
            "{\"kind\":\"kpis\",\"company\":\"SKT\",\"basis\":\"연결\"}", "{\"kind\":\"kpis\",\"company\":\"SKT\",\"unit\":\"won\"}",
            "{\"kind\":\"kpis\",\"company\":\"SKT\",\"analysisId\":0}"})
    void 차트_인자가_틀리면_400이고_조회하지_않는다(String body) throws Exception {
        mvc.perform(post("/api/v1/dashboard/charts").contentType(MediaType.APPLICATION_JSON).content(body)
                        .header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.error.code").value("C001"));
        verifyNoInteractions(dataSync, retrieval, analyses);
    }

    @Test
    void 차트도_토큰이_없으면_401이고_활성판이_없으면_503이다() throws Exception {
        String body = "{\"kind\":\"kpis\",\"company\":\"SKT\"}";
        mvc.perform(post("/api/v1/dashboard/charts").contentType(MediaType.APPLICATION_JSON).content(body))
                .andExpect(status().isUnauthorized());
        verifyNoInteractions(dataSync, retrieval);
        when(dataSync.activeVersion()).thenReturn(Optional.empty());
        mvc.perform(post("/api/v1/dashboard/charts").contentType(MediaType.APPLICATION_JSON).content(body)
                        .header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isServiceUnavailable()).andExpect(jsonPath("$.error.code").value("F002"));
        verifyNoInteractions(retrieval);
    }

    @Test
    void 분석_번호가_있으면_분석_당시_판과_기준_시점으로_그리고_사용자_권한으로_확인한다() throws Exception {
        activeVersion();
        LocalDate asOf = LocalDate.of(2025, 9, 30);
        DataVersion pinned = mock(DataVersion.class);
        when(pinned.getId()).thenReturn(2L);
        when(pinned.getFilePath()).thenReturn("duckdb/finance-5.duckdb");
        when(analyses.chartScope(7L, 42L)).thenReturn(new AnalysisChartScope(2L, asOf));
        when(dataSync.version(2L)).thenReturn(Optional.of(pinned));
        when(retrieval.chart(any(), any(), any())).thenReturn(json.readValue(CHART, ChartSpecResponse.class));

        mvc.perform(post("/api/v1/dashboard/charts").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"kind\":\"perf_combo\",\"company\":\"SKT\",\"analysisId\":42}")
                        .header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isOk()).andExpect(jsonPath("$.data.kind").value("perf_combo"));
        verify(retrieval).chart(new RetrievalVersion(2L, "duckdb/finance-5.duckdb"), asOf,
                new ChartRequest("perf_combo", "SKT", "y", "consolidated", "eok", 42L));
        verify(dataSync, never()).activeVersion();
    }

    @Test
    void 분석_당시_자료가_없으면_410_F003이고_볼_권한이_없으면_403_K001이다() throws Exception {
        String body = "{\"kind\":\"kpis\",\"company\":\"SKT\",\"analysisId\":42}";
        when(analyses.chartScope(7L, 42L)).thenReturn(new AnalysisChartScope(null, LocalDate.of(2025, 9, 30)));
        mvc.perform(post("/api/v1/dashboard/charts").contentType(MediaType.APPLICATION_JSON).content(body)
                        .header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isGone()).andExpect(jsonPath("$.error.code").value("F003"));

        when(analyses.chartScope(7L, 42L)).thenThrow(new BusinessException(ErrorCode.CANVAS_ACCESS_DENIED));
        mvc.perform(post("/api/v1/dashboard/charts").contentType(MediaType.APPLICATION_JSON).content(body)
                        .header(HttpHeaders.AUTHORIZATION, token("USER")))
                .andExpect(status().isForbidden()).andExpect(jsonPath("$.error.code").value("K001"));
        verifyNoInteractions(retrieval);
    }
}
