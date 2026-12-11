package com.telescope.auth.user.controller;

import com.jayway.jsonpath.JsonPath;
import com.telescope.auth.user.entity.User;
import com.telescope.auth.user.entity.UserRole;
import com.telescope.auth.user.repository.RefreshTokenRepository;
import com.telescope.auth.user.repository.UserRepository;
import com.telescope.common.test.MutableClock;
import com.telescope.common.test.TestcontainersConfig;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.context.annotation.Primary;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.RequestBuilder;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.transaction.annotation.Transactional;

import java.time.Duration;
import java.time.LocalDateTime;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * 리프레시 토큰(#541, #920)을 실제 보안 설정 · DB로 확인한다. 재발급하면 쓴 토큰은 유예 시간 뒤부터 쓸 수 없고, 로그아웃 · 만료 · 강퇴 뒤에는 쓸 수 없다.
 * 각 테스트는 트랜잭션 안에서 돌고 끝나면 되돌린다.
 */
@SpringBootTest
@AutoConfigureMockMvc
@Import({TestcontainersConfig.class, RefreshTokenApiIntegrationTest.ClockOverride.class})
@Transactional
class RefreshTokenApiIntegrationTest {

    @TestConfiguration(proxyBeanMethods = false)
    static class ClockOverride {
        @Bean
        @Primary
        MutableClock testClock() {
            return new MutableClock(LocalDateTime.of(2026, 12, 7, 9, 0));
        }
    }

    @Autowired MockMvc mvc;
    @Autowired UserRepository userRepository;
    @Autowired RefreshTokenRepository refreshTokenRepository;
    @Autowired PasswordEncoder passwordEncoder;
    @Autowired MutableClock clock;

    String adminToken;
    Long userId;

    @BeforeEach
    void setUp() throws Exception {
        clock.set(LocalDateTime.of(2026, 12, 7, 9, 0));
        userRepository.save(User.create("RA001", passwordEncoder.encode("admin-pw-1"), "토큰관리자", null, null, UserRole.ADMIN));
        userId = userRepository.save(User.create("RU001", passwordEncoder.encode("user-pw-1"), "토큰회원", null, null, UserRole.USER)).getId();
        adminToken = "Bearer " + JsonPath.read(login("RA001", "admin-pw-1"), "$.data.accessToken");
    }

    @Test
    void 로그인하면_리프레시_토큰을_주고_해시만_저장한다() throws Exception {
        String body = login("RU001", "user-pw-1");
        String refresh = JsonPath.read(body, "$.data.refreshToken");

        assertThat(JsonPath.<Integer>read(body, "$.data.refreshExpiresIn")).isEqualTo(14 * 24 * 3600);
        assertThat(refreshTokenRepository.findAll()).noneMatch((t) -> t.getTokenHash().equals(refresh))
                .anyMatch((t) -> t.getUserId().equals(userId));
    }

    @Test
    void 액세스_토큰이_만료돼도_리프레시_토큰으로_새로_받고_쓴_토큰은_다시_못_쓴다() throws Exception {
        String refresh = JsonPath.read(login("RU001", "user-pw-1"), "$.data.refreshToken");
        clock.advance(Duration.ofHours(2));  // 액세스 토큰(1시간) 만료

        String body = refresh(refresh).andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
        String access = JsonPath.read(body, "$.data.accessToken");
        String next = JsonPath.read(body, "$.data.refreshToken");

        assertThat(next).isNotEqualTo(refresh);
        mvc.perform(get("/api/v1/users/me").header(HttpHeaders.AUTHORIZATION, "Bearer " + access)).andExpect(status().isOk());
        next = JsonPath.read(refresh(next).andExpect(status().isOk()).andReturn().getResponse().getContentAsString(), "$.data.refreshToken");
        clock.advance(Duration.ofMinutes(1));
        expectError(refresh(refresh), 401, "A011");      // 유예가 지난 토큰은 못 씀
    }

    /** 서버는 재발급했는데 화면이 응답을 못 받은 경우(#920). 처음 쓴 때부터 1분 안이면 같은 토큰으로 다시 받는다 */
    @Test
    void 방금_쓴_토큰은_유예_시간_안에_다시_받아_주고_다시_써도_유예가_늘지_않는다() throws Exception {
        String first = JsonPath.read(login("RU001", "user-pw-1"), "$.data.refreshToken");
        String lost = next(first);
        clock.advance(Duration.ofSeconds(59));
        String again = next(first);

        assertThat(again).isNotEqualTo(lost);
        refresh(again).andExpect(status().isOk());

        clock.advance(Duration.ofSeconds(1));  // 처음 쓴 때부터 1분
        expectError(refresh(first), 401, "A011");
    }

    /** 유예가 지난 재사용은 탈취로 본다(#920). 어느 쪽이 탈취한 쪽인지 모르므로 그 로그인 전체를 끊고, 다른 기기는 그대로 둔다 */
    @Test
    void 유예_뒤에_쓴_토큰이_다시_오면_그_로그인의_토큰만_모두_폐기한다() throws Exception {
        String first = JsonPath.read(login("RU001", "user-pw-1"), "$.data.refreshToken");
        String other = JsonPath.read(login("RU001", "user-pw-1"), "$.data.refreshToken");  // 다른 기기
        String latest = next(next(first));
        clock.advance(Duration.ofMinutes(1));

        expectError(refresh(first), 401, "A011");

        expectError(refresh(latest), 401, "A011");
        refresh(other).andExpect(status().isOk());
    }

    @Test
    void 로그아웃하면_같은_로그인에서_나온_토큰이_모두_폐기되고_유예도_끝난다() throws Exception {
        String first = JsonPath.read(login("RU001", "user-pw-1"), "$.data.refreshToken");
        String other = JsonPath.read(login("RU001", "user-pw-1"), "$.data.refreshToken");
        String lost = next(first);
        String current = next(first);

        perform(refreshBody("/api/v1/auth/logout", current)).andExpect(status().isOk());

        expectError(refresh(first), 401, "A011");
        expectError(refresh(lost), 401, "A011");
        refresh(other).andExpect(status().isOk());
    }

    @Test
    void 로그아웃하면_리프레시_토큰을_못_쓰고_다시_로그아웃해도_200() throws Exception {
        String refresh = JsonPath.read(login("RU001", "user-pw-1"), "$.data.refreshToken");

        perform(refreshBody("/api/v1/auth/logout", refresh)).andExpect(status().isOk());
        perform(refreshBody("/api/v1/auth/logout", refresh)).andExpect(status().isOk());
        expectError(refresh(refresh), 401, "A011");
    }

    @Test
    void 유효_기간이_지나거나_없는_토큰이면_A011() throws Exception {
        String refresh = JsonPath.read(login("RU001", "user-pw-1"), "$.data.refreshToken");
        clock.advance(Duration.ofDays(14));

        expectError(refresh(refresh), 401, "A011");
        expectError(refresh("not-a-token"), 401, "A011");
        expectError(perform(refreshBody("/api/v1/auth/refresh", "")), 400, "C001");
    }

    /** 강퇴하면 리프레시 토큰을 모두 폐기한다. 다시 승인돼도 강퇴 전에 받은 토큰은 살아나지 않고, 비밀번호로 새로 로그인해야 한다 */
    @Test
    void 강퇴하면_리프레시_토큰이_모두_폐기되고_다시_승인돼도_살아나지_않는다() throws Exception {
        String first = JsonPath.read(login("RU001", "user-pw-1"), "$.data.refreshToken");
        String second = JsonPath.read(login("RU001", "user-pw-1"), "$.data.refreshToken");  // 다른 기기

        mvc.perform(post("/api/v1/users/{id}/remove", userId).header(HttpHeaders.AUTHORIZATION, adminToken)).andExpect(status().isOk());
        assertThat(refreshTokenRepository.findAll()).noneMatch((t) -> t.getUserId().equals(userId));
        expectError(refresh(first), 401, "A011");

        clock.advance(Duration.ofMinutes(10));
        mvc.perform(post("/api/v1/users/{id}/approve", userId).header(HttpHeaders.AUTHORIZATION, adminToken)).andExpect(status().isOk());
        expectError(refresh(second), 401, "A011");
        String fresh = JsonPath.read(login("RU001", "user-pw-1"), "$.data.refreshToken");
        refresh(fresh).andExpect(status().isOk());
    }

    @Test
    void 액세스_토큰이_만료된_채로_붙어_와도_재발급과_로그아웃은_통과한다() throws Exception {
        String body = login("RU001", "user-pw-1");
        String access = JsonPath.read(body, "$.data.accessToken");
        String refresh = JsonPath.read(body, "$.data.refreshToken");
        clock.advance(Duration.ofHours(2));

        String next = JsonPath.read(mvc.perform(post("/api/v1/auth/refresh").header(HttpHeaders.AUTHORIZATION, "Bearer " + access)
                        .contentType(MediaType.APPLICATION_JSON).content(json(refresh)))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString(), "$.data.refreshToken");
        mvc.perform(post("/api/v1/auth/logout").header(HttpHeaders.AUTHORIZATION, "Bearer " + access)
                        .contentType(MediaType.APPLICATION_JSON).content(json(next)))
                .andExpect(status().isOk());
    }

    private String login(String employeeNo, String password) throws Exception {
        return mvc.perform(post("/api/v1/auth/login").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"employeeNo\":\"" + employeeNo + "\",\"password\":\"" + password + "\"}"))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
    }

    /** 재발급받아 새 리프레시 토큰을 돌려준다 */
    private String next(String token) throws Exception {
        return JsonPath.read(refresh(token).andExpect(status().isOk()).andReturn().getResponse().getContentAsString(), "$.data.refreshToken");
    }

    private ResultActions refresh(String token) throws Exception {
        return perform(refreshBody("/api/v1/auth/refresh", token));
    }

    private RequestBuilder refreshBody(String path, String token) {
        return post(path).contentType(MediaType.APPLICATION_JSON).content(json(token));
    }

    private ResultActions perform(RequestBuilder request) throws Exception {
        return mvc.perform(request);
    }

    private static String json(String token) {
        return "{\"refreshToken\":\"" + token + "\"}";
    }

    private static void expectError(ResultActions result, int status, String code) throws Exception {
        result.andExpect(status().is(status)).andExpect(jsonPath("$.error.code").value(code));
    }
}
