package com.telescope.common.auth;

import com.telescope.common.exception.ErrorCode;
import com.telescope.common.response.ApiResponse;
import jakarta.servlet.DispatcherType;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.security.config.annotation.method.configuration.EnableMethodSecurity;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.authentication.UsernamePasswordAuthenticationFilter;
import org.springframework.util.StringUtils;
import tools.jackson.databind.json.JsonMapper;

import java.io.IOException;

/**
 * HTTP 인증·인가 설정. 세션 없이 요청마다 JWT로 인증한다.
 *
 * <ul>
 *   <li>공개: {@code /actuator/health}(하위 프로브 경로 포함), {@code /actuator/prometheus}(켠 서비스만), {@code POST /api/v1/auth/login}·{@code /signup}·{@code /refresh}·{@code /logout}(#541), WebSocket 연결 주소 {@code /api/v1/ws}.
 *       WebSocket은 브라우저가 연결 요청에 헤더를 붙일 수 없어 STOMP {@code CONNECT}에서 인증한다
 *       ({@link StompAuthChannelInterceptor}, docs/backend/canvas.md 6장).</li>
 *   <li>공개: Swagger 화면({@code app.docs.base-path} 아래, 설정한 서비스만).</li>
 *   <li>그 밖의 경로는 인증이 필요하다. 관리자 전용 기능은 메서드에 {@code @PreAuthorize("hasRole('ADMIN')")}를 단다.</li>
 *   <li>실패 응답은 {@code ApiResponse} 형식: 인증 없음·위조 401 {@code A002}, 만료 401 {@code A003}, 권한 부족 403 {@code A004},
 *       강퇴된 회원 403 {@code A009}(#516).</li>
 * </ul>
 */
@Configuration
@EnableMethodSecurity
public class SecurityConfig {

    private static final JsonMapper MAPPER = JsonMapper.builder().build();

    @Bean
    SecurityFilterChain securityFilterChain(HttpSecurity http, JwtTokenProvider tokenProvider,
            ObjectProvider<AccountStatusGuard> accountStatusGuard,
            @Value("${app.internal-api-key:}") String internalApiKey,
            @Value("${app.docs.base-path:}") String docsBasePath) throws Exception {
        return http
                .csrf(AbstractHttpConfigurer::disable)
                .formLogin(AbstractHttpConfigurer::disable)
                .httpBasic(AbstractHttpConfigurer::disable)
                .logout(AbstractHttpConfigurer::disable)
                .requestCache(AbstractHttpConfigurer::disable)
                .sessionManagement(session -> session.sessionCreationPolicy(SessionCreationPolicy.STATELESS))
                .authorizeHttpRequests(auth -> {
                    if (StringUtils.hasText(docsBasePath)) {
                        // Swagger 화면과 API 명세(#371). 화면만 공개이고 API 호출에는 토큰이 필요하다
                        auth.requestMatchers(HttpMethod.GET, docsBasePath + "/docs", docsBasePath + "/openapi/**",
                                docsBasePath + "/swagger-ui/**").permitAll();
                    }
                    auth
                        // 컨트롤러 밖 오류를 Boot 오류 처리로 넘길 때 401로 덮이지 않게 한다
                        .dispatcherTypeMatchers(DispatcherType.ERROR).permitAll()
                        // K8s 프로브가 /actuator/health(startup)와 /health/readiness·/health/liveness를 부른다(infra/k8s/backend.yaml)
                        .requestMatchers(HttpMethod.GET, "/actuator/health", "/actuator/health/**").permitAll()
                        // 지표 수집기는 토큰이 없다. Ingress가 /actuator로 보내지 않아 클러스터 안에서만 닿는다(#295)
                        .requestMatchers(HttpMethod.GET, "/actuator/prometheus").permitAll()
                        .requestMatchers(HttpMethod.POST, "/api/v1/auth/login", "/api/v1/auth/signup").permitAll()
                        // 토큰 재발급 · 로그아웃은 액세스 토큰이 만료된 뒤에도 불러야 하므로 리프레시 토큰만으로 받는다(#541)
                        .requestMatchers(HttpMethod.POST, "/api/v1/auth/refresh", "/api/v1/auth/logout").permitAll()
                        .requestMatchers(HttpMethod.GET, "/api/v1/ws").permitAll()
                        .requestMatchers(InternalApiKeyFilter.PATH_PREFIX + "**").permitAll()
                        .anyRequest().authenticated();
                })
                .exceptionHandling(handling -> handling
                        .authenticationEntryPoint((request, response, e) -> {
                            Object error = request.getAttribute(JwtAuthenticationFilter.AUTH_ERROR_ATTRIBUTE);
                            write(response, error instanceof ErrorCode code ? code : ErrorCode.UNAUTHENTICATED);
                        })
                        .accessDeniedHandler((request, response, e) -> write(response, ErrorCode.ACCESS_DENIED)))
                .addFilterBefore(new JwtAuthenticationFilter(tokenProvider,
                        // 앱은 자동 설정(AuthConfig)이 늘 등록한다. 자동 설정이 빠지는 웹 슬라이스 테스트만 검사 없이 둔다
                        accountStatusGuard.getIfAvailable(() -> AccountStatusGuard.NONE)), UsernamePasswordAuthenticationFilter.class)
                .addFilterBefore(new InternalApiKeyFilter(internalApiKey, SecurityConfig::write), JwtAuthenticationFilter.class)
                .build();
    }

    /** 비밀번호 해시. 평문은 저장하지 않는다. */
    @Bean
    PasswordEncoder passwordEncoder() {
        return new BCryptPasswordEncoder();
    }

    private static void write(HttpServletResponse response, ErrorCode code) throws IOException {
        response.setStatus(code.getStatus().value());
        response.setContentType(MediaType.APPLICATION_JSON_VALUE);
        response.setCharacterEncoding("UTF-8");
        MAPPER.writeValue(response.getOutputStream(), ApiResponse.fail(code));
    }
}
