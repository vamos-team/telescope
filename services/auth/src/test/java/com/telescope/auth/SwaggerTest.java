package com.telescope.auth;

import com.telescope.common.test.TestcontainersConfig;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.test.web.servlet.MockMvc;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 토큰 없이 부르는 로그인·회원가입은 Swagger 명세에서도 토큰을 요구하지 않는다(#371). */
@SpringBootTest(classes = AuthApplication.class,
        properties = {"app.docs.base-path=/api/v1/auth", "springdoc.api-docs.path=/api/v1/auth/openapi"})
@AutoConfigureMockMvc
@Import(TestcontainersConfig.class)
class SwaggerTest {

    @Autowired MockMvc mvc;

    @Test
    void 로그인과_회원가입은_토큰을_요구하지_않는다() throws Exception {
        mvc.perform(get("/api/v1/auth/openapi"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.security[0].token").exists())
                .andExpect(jsonPath("$.paths['/api/v1/auth/login'].post.security").isEmpty())
                .andExpect(jsonPath("$.paths['/api/v1/auth/signup'].post.security").isEmpty())
                .andExpect(jsonPath("$.paths['/api/v1/users/me'].get.security").doesNotExist());
    }
}
