package com.telescope.research;

import com.telescope.common.test.TestcontainersConfig;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.test.web.servlet.MockMvc;

import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.not;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** Swagger 화면은 토큰 없이 열리고, 나머지 API는 그대로 막혀 있다(#371). */
@SpringBootTest
@AutoConfigureMockMvc
@Import(TestcontainersConfig.class)
class SwaggerTest {

    @Autowired MockMvc mvc;

    @Test
    void 명세에는_공개_API와_토큰_입력만_있다() throws Exception {
        mvc.perform(get("/api/v1/openapi"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.paths['/api/v1/documents/{id}']").exists())
                .andExpect(jsonPath("$.components.securitySchemes.token.scheme").value("bearer"))
                .andExpect(jsonPath("$.servers[0].url").value("/"))
                .andExpect(content().string(not(containsString("/internal/"))));
    }

    @Test
    void 화면은_토큰_없이_열리고_API는_막힌다() throws Exception {
        mvc.perform(get("/api/v1/docs")).andExpect(status().is3xxRedirection());
        mvc.perform(get("/api/v1/swagger-ui/index.html")).andExpect(status().isOk());
        mvc.perform(get("/api/v1/documents/1")).andExpect(status().isUnauthorized());
    }
}
