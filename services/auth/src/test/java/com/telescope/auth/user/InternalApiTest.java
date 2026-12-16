package com.telescope.auth.user;

import com.telescope.common.auth.InternalApiKeyFilter;

import com.telescope.auth.AuthApplication;
import com.telescope.auth.user.entity.User;
import com.telescope.auth.user.entity.UserRole;
import com.telescope.auth.user.repository.UserRepository;

import com.telescope.common.test.TestcontainersConfig;
import org.springframework.http.MediaType;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.test.web.servlet.MockMvc;

import java.time.Instant;
import java.util.stream.Collectors;
import java.util.stream.LongStream;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest(classes = AuthApplication.class, properties = "app.internal-api-key=test-internal-key")
@AutoConfigureMockMvc
@Import(TestcontainersConfig.class)
class InternalApiTest {

    private static final String KEY = "test-internal-key";

    @Autowired MockMvc mvc;
    @Autowired UserRepository userRepository;
    @Autowired PasswordEncoder passwordEncoder;

    @Test
    void 내부_키가_없으면_401() throws Exception {
        mvc.perform(get("/internal/v1/users/summaries").param("ids", "1"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("A002"));
    }

    @Test
    void 내부_키가_틀리면_401() throws Exception {
        mvc.perform(get("/internal/v1/users/summaries").param("ids", "1").header(InternalApiKeyFilter.HEADER, "wrong"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void 사용자_요약은_내부_키로_조회되고_없는_사용자는_빠진다() throws Exception {
        mvc.perform(get("/internal/v1/users/summaries").param("ids", "987654321").header(InternalApiKeyFilter.HEADER, KEY))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data").isEmpty());
    }

    @Test
    void 사용자_요약은_한_번에_500명까지() throws Exception {
        String ids = LongStream.rangeClosed(1, 501).mapToObj(Long::toString).collect(Collectors.joining(","));
        mvc.perform(get("/internal/v1/users/summaries").param("ids", ids).header(InternalApiKeyFilter.HEADER, KEY))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("C001"));
    }

    /** 회원 상태(#516). canvas · research가 강퇴된 회원의 토큰을 막을 때 부른다. 없는 회원은 404 */
    @Test
    void 회원_상태는_내부_키로_조회되고_없는_회원은_404() throws Exception {
        User user = userRepository.save(User.create("IS001", "hash", "상태확인", null, null, UserRole.USER));

        mvc.perform(get("/internal/v1/users/{id}/status", user.getId()).header(InternalApiKeyFilter.HEADER, KEY))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.id").value(user.getId()))
                .andExpect(jsonPath("$.data.status").value("APPROVED"));
        mvc.perform(get("/internal/v1/users/{id}/status", 987_654_321L).header(InternalApiKeyFilter.HEADER, KEY))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error.code").value("C002"));
        mvc.perform(get("/internal/v1/users/{id}/status", user.getId()))
                .andExpect(status().isUnauthorized());
        userRepository.delete(user);
    }

    /** 강퇴된 회원은 강퇴 시각을 함께 돌려준다. 다른 서비스가 강퇴 전에 받은 토큰을 가려낼 때 쓴다(#516) */
    @Test
    void 강퇴된_회원의_상태는_강퇴_시각을_담는다() throws Exception {
        User user = User.create("IS002", "hash", "강퇴확인", null, null, UserRole.USER);
        user.remove(Instant.parse("2026-12-07T01:02:03.456Z"));
        user = userRepository.save(user);

        mvc.perform(get("/internal/v1/users/{id}/status", user.getId()).header(InternalApiKeyFilter.HEADER, KEY))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value("REMOVED"))
                .andExpect(jsonPath("$.data.removedAt").value("2026-12-07T01:02:03.456Z"));
        userRepository.delete(user);
    }

    /** 비밀번호 재확인(#986). 틀려도 200 matched=false이고 로그인과 같은 잠금에 걸린다 */
    @Test
    void 비밀번호_재확인은_맞으면_true_틀리면_false이고_틀린_횟수는_로그인_잠금으로_센다() throws Exception {
        User user = userRepository.save(User.create("PC001", passwordEncoder.encode("right-pw-1"), "재확인", null, null, UserRole.ADMIN));
        String url = "/internal/v1/users/{id}/password-check";

        mvc.perform(post(url, user.getId()).header(InternalApiKeyFilter.HEADER, KEY)
                        .contentType(MediaType.APPLICATION_JSON).content("{\"password\":\"right-pw-1\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.matched").value(true));
        for (int i = 0; i < 5; i++) {
            mvc.perform(post(url, user.getId()).header(InternalApiKeyFilter.HEADER, KEY)
                            .contentType(MediaType.APPLICATION_JSON).content("{\"password\":\"wrong\"}"))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.data.matched").value(false));
        }
        // 다섯 번 틀려 잠기면 맞는 비밀번호도 비교하지 않는다(로그인 잠금과 같다)
        mvc.perform(post(url, user.getId()).header(InternalApiKeyFilter.HEADER, KEY)
                        .contentType(MediaType.APPLICATION_JSON).content("{\"password\":\"right-pw-1\"}"))
                .andExpect(status().isTooManyRequests())
                .andExpect(jsonPath("$.error.code").value("A006"));
        mvc.perform(post(url, 987_654_321L).header(InternalApiKeyFilter.HEADER, KEY)
                        .contentType(MediaType.APPLICATION_JSON).content("{\"password\":\"x\"}"))
                .andExpect(status().isNotFound());
        mvc.perform(post(url, user.getId()).contentType(MediaType.APPLICATION_JSON).content("{\"password\":\"x\"}"))
                .andExpect(status().isUnauthorized());
        userRepository.delete(user);
    }
}
