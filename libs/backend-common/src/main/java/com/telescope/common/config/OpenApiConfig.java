package com.telescope.common.config;

import io.swagger.v3.oas.models.Components;
import io.swagger.v3.oas.models.OpenAPI;
import io.swagger.v3.oas.models.info.Info;
import io.swagger.v3.oas.models.security.SecurityRequirement;
import io.swagger.v3.oas.models.security.SecurityScheme;
import io.swagger.v3.oas.models.servers.Server;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import java.util.List;

/** API 문서(Swagger)의 공통 설정(#371). 화면 주소는 {@code docs/backend/api-spec.md} 1장. */
@Configuration
public class OpenApiConfig {

    private static final String TOKEN = "token";

    /**
     * 제목과 토큰 입력을 설정한다. 호출 주소를 {@code /}로 고정해 화면을 연 주소로 요청한다. 서버가 주소를 추측하면
     * Ingress 뒤에서 {@code http}가 되어 브라우저가 요청을 막는다.
     */
    @Bean
    OpenAPI openApi(@Value("${spring.application.name:telescope}") String name) {
        return new OpenAPI()
                .info(new Info().title(name).version("v1")
                        .description("로그인(POST /api/v1/auth/login) 응답의 accessToken을 Authorize에 넣으면 인증이 필요한 API를 호출할 수 있다."))
                .servers(List.of(new Server().url("/")))
                .components(new Components().addSecuritySchemes(TOKEN,
                        new SecurityScheme().type(SecurityScheme.Type.HTTP).scheme("bearer").bearerFormat("JWT")))
                .addSecurityItem(new SecurityRequirement().addList(TOKEN));
    }
}
