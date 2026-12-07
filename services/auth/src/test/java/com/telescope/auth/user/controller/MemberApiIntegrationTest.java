package com.telescope.auth.user.controller;

import com.jayway.jsonpath.JsonPath;
import com.telescope.auth.user.entity.User;
import com.telescope.auth.user.entity.UserRole;
import com.telescope.auth.user.entity.UserStatus;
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
import org.springframework.transaction.annotation.Transactional;

import java.time.Duration;
import java.time.LocalDateTime;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.notNullValue;
import static org.hamcrest.Matchers.nullValue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * 회원가입 관리자 승인 · 거절, 강퇴와 회원 관리 API(#228, #515)를 실제 보안 설정·DB로 확인한다.
 * 가입 → 승인 대기 → 관리자가 목록에서 확인 · 승인 → 로그인 흐름과 관리자 전용 권한을 본다.
 * 각 테스트는 트랜잭션 안에서 돌고 끝나면 되돌린다.
 */
@SpringBootTest
@AutoConfigureMockMvc
@Import({TestcontainersConfig.class, MemberApiIntegrationTest.ClockOverride.class})
@Transactional
class MemberApiIntegrationTest {

    /** 강퇴 전 토큰을 가려내는 시각 비교(#516)를 확인하려고 시각을 앞으로 돌린다 */
    @TestConfiguration(proxyBeanMethods = false)
    static class ClockOverride {
        @Bean
        @Primary
        MutableClock testClock() {
            return new MutableClock(LocalDateTime.of(2026, 11, 27, 9, 0));
        }
    }

    @Autowired MockMvc mvc;
    @Autowired UserRepository userRepository;
    @Autowired PasswordEncoder passwordEncoder;
    @Autowired MutableClock clock;

    String adminToken;
    String userToken;

    @BeforeEach
    void setUp() throws Exception {
        userRepository.save(User.create("MA001", passwordEncoder.encode("admin-pw-1"), "회원관리자", null, null, UserRole.ADMIN));
        userRepository.save(User.create("MU001", passwordEncoder.encode("user-pw-1"), "일반회원", "재무팀", null, UserRole.USER));
        adminToken = login("MA001", "admin-pw-1");
        userToken = login("MU001", "user-pw-1");
    }

    /** 가입부터 승인, 로그인까지 한 흐름. 승인 대기 회원은 대기 목록에 보이고 승인하면 로그인할 수 있다. */
    @Test
    void 가입한_회원을_관리자가_승인하면_로그인할_수_있다() throws Exception {
        signup("MP001", "pending-pw-1", "승인대기");
        Long id = userRepository.findByEmployeeNo("MP001").orElseThrow().getId();
        mvc.perform(loginRequest("MP001", "pending-pw-1")).andExpect(jsonPath("$.error.code").value("A007"));

        String pending = mvc.perform(get("/api/v1/users/members").param("status", "PENDING").header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(status().isOk())
                .andReturn().getResponse().getContentAsString();
        List<String> pendingNos = JsonPath.read(pending, "$.data[*].employeeNo");
        assertThat(pendingNos).contains("MP001").doesNotContain("MA001", "MU001");

        mvc.perform(post("/api/v1/users/{id}/approve", id).header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.employeeNo").value("MP001"))
                .andExpect(jsonPath("$.data.status").value("APPROVED"))
                .andExpect(jsonPath("$.data.role").value("USER"))
                .andExpect(jsonPath("$.data.reappliedAt").value(nullValue()));  // 처음 가입은 재신청이 아니다(#535)

        mvc.perform(loginRequest("MP001", "pending-pw-1")).andExpect(status().isOk());
    }

    /** 전체 목록은 상태와 관계없이 모든 회원을 최근 가입순으로 담고, 비밀번호 해시는 담지 않는다. */
    @Test
    void 전체_회원_목록은_승인_대기와_승인된_회원을_모두_담는다() throws Exception {
        signup("MP002", "pending-pw-1", "대기둘");

        String body = mvc.perform(get("/api/v1/users/members").header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].employeeNo").value("MP002"))  // 최근 가입이 먼저
                .andExpect(jsonPath("$.data[0].status").value("PENDING"))
                .andExpect(jsonPath("$.data[0].createdAt").isString())
                .andExpect(jsonPath("$.data[0].passwordHash").doesNotExist())
                .andReturn().getResponse().getContentAsString();
        List<String> nos = JsonPath.read(body, "$.data[*].employeeNo");
        assertThat(nos).contains("MP002", "MA001", "MU001");
    }

    /** 이미 승인된 회원을 다시 승인해도 오류 없이 그대로다. */
    @Test
    void 이미_승인된_회원을_승인해도_200() throws Exception {
        Long id = userRepository.findByEmployeeNo("MU001").orElseThrow().getId();

        mvc.perform(post("/api/v1/users/{id}/approve", id).header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value("APPROVED"));
    }

    @Test
    void 없는_회원을_승인하면_404_C002() throws Exception {
        mvc.perform(post("/api/v1/users/{id}/approve", 999_999L).header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error.code").value("C002"));
    }

    /** 회원 관리는 관리자 전용이다. 일반 회원은 403 A004, 토큰이 없으면 401 A002. */
    @Test
    void 관리자가_아니면_목록과_승인을_쓸_수_없다() throws Exception {
        signup("MP003", "pending-pw-1", "대기셋");
        Long id = userRepository.findByEmployeeNo("MP003").orElseThrow().getId();

        mvc.perform(get("/api/v1/users/members").header(HttpHeaders.AUTHORIZATION, userToken))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("A004"));
        mvc.perform(post("/api/v1/users/{id}/approve", id).header(HttpHeaders.AUTHORIZATION, userToken))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("A004"));
        mvc.perform(get("/api/v1/users/members"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("A002"));

        assertThat(userRepository.findByEmployeeNo("MP003").orElseThrow().isApproved()).isFalse();
    }

    /** 승인 대기 회원은 아직 서비스를 쓸 수 없으므로 캔버스 공유 초대용 사람 찾기에 나오지 않는다. */
    @Test
    void 승인_대기_회원은_사람_찾기에_나오지_않고_승인되면_나온다() throws Exception {
        signup("MP004", "pending-pw-1", "찾기대기");
        Long id = userRepository.findByEmployeeNo("MP004").orElseThrow().getId();

        mvc.perform(get("/api/v1/users").param("q", "찾기대기").header(HttpHeaders.AUTHORIZATION, userToken))
                .andExpect(jsonPath("$.data").isEmpty());
        mvc.perform(post("/api/v1/users/{id}/approve", id).header(HttpHeaders.AUTHORIZATION, adminToken));
        mvc.perform(get("/api/v1/users").param("q", "찾기대기").header(HttpHeaders.AUTHORIZATION, userToken))
                .andExpect(jsonPath("$.data[0].employeeNo").value("MP004"));
    }

    /** 거절 → 로그인 A008 → 같은 사번으로 재신청 → 다시 승인 대기 → 승인 → 새 비밀번호로 로그인(#515). */
    @Test
    void 거절된_회원은_로그인할_수_없고_다시_신청해_승인받을_수_있다() throws Exception {
        signup("MR001", "first-pw-1", "거절대상");
        Long id = userRepository.findByEmployeeNo("MR001").orElseThrow().getId();

        mvc.perform(post("/api/v1/users/{id}/reject", id).header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value("REJECTED"));
        // 다시 눌러도 그대로 200
        mvc.perform(post("/api/v1/users/{id}/reject", id).header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value("REJECTED"));
        mvc.perform(loginRequest("MR001", "first-pw-1"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("A008"));
        mvc.perform(get("/api/v1/users/members").param("status", "REJECTED").header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(jsonPath("$.data[0].employeeNo").value("MR001"));

        // 재신청 시각을 정해 둔다. 시계는 테스트끼리 같이 쓰므로 앞으로만 옮기는 대신 값을 정한다(토큰 유효 기간 안)
        clock.set(LocalDateTime.of(2026, 11, 27, 9, 10));
        signup("MR001", "second-pw-1", "재신청");
        mvc.perform(loginRequest("MR001", "second-pw-1")).andExpect(jsonPath("$.error.code").value("A007"));
        // 승인 대기 목록에서 재신청을 처음 가입과 구분할 수 있다(#535)
        mvc.perform(get("/api/v1/users/members").param("status", "PENDING").header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(jsonPath("$.data[?(@.employeeNo == 'MR001')].reappliedAt").value("2026-11-27T09:10:00"))
                // 거절만 됐던 사번은 강퇴 시각이 없다. 화면은 이어받을 페이지가 없다고 보고 승인 전에 묻지 않는다
                .andExpect(jsonPath("$.data[?(@.employeeNo == 'MR001')].removedAt").value(contains(nullValue())));
        mvc.perform(post("/api/v1/users/{id}/approve", id).header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(jsonPath("$.data.name").value("재신청"))
                .andExpect(jsonPath("$.data.reappliedAt").value("2026-11-27T09:10:00"));  // 승인 뒤에도 남는다
        mvc.perform(loginRequest("MR001", "second-pw-1")).andExpect(status().isOk());
        mvc.perform(loginRequest("MR001", "first-pw-1")).andExpect(jsonPath("$.error.code").value("A001"));
    }

    /** 강퇴하면 로그인 A009, 사람 찾기에서 빠지고, 같은 사번으로 다시 신청하면 같은 ID로 승인 대기가 된다(#515). */
    @Test
    void 강퇴된_회원은_로그인과_사람_찾기에서_빠지고_다시_신청할_수_있다() throws Exception {
        Long id = userRepository.findByEmployeeNo("MU001").orElseThrow().getId();

        mvc.perform(post("/api/v1/users/{id}/remove", id).header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value("REMOVED"));
        mvc.perform(loginRequest("MU001", "user-pw-1"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("A009"));
        mvc.perform(get("/api/v1/users").param("q", "일반회원").header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(jsonPath("$.data").isEmpty());

        signup("MU001", "again-pw-1", "다시온회원");
        User again = userRepository.findByEmployeeNo("MU001").orElseThrow();
        assertThat(again.getId()).isEqualTo(id);
        assertThat(again.getStatus()).isEqualTo(UserStatus.PENDING);
        assertThat(again.getReappliedAt()).isNotNull();
        // 강퇴 후 재신청은 강퇴 시각이 응답에 실린다. 화면은 예전 페이지를 이어받는다고 승인 전에 묻는다(#536 리뷰)
        mvc.perform(get("/api/v1/users/members").param("status", "PENDING").header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(jsonPath("$.data[?(@.employeeNo == 'MU001')].removedAt").value(contains(notNullValue())));
    }

    /** 강퇴하면 그 전에 받은 토큰도 바로 막힌다(#516). auth는 요청마다 DB로 회원 상태를 본다 */
    @Test
    void 강퇴된_회원은_이미_받은_토큰으로도_바로_막힌다() throws Exception {
        Long id = userRepository.findByEmployeeNo("MU001").orElseThrow().getId();
        mvc.perform(get("/api/v1/users/me").header(HttpHeaders.AUTHORIZATION, userToken)).andExpect(status().isOk());

        mvc.perform(post("/api/v1/users/{id}/remove", id).header(HttpHeaders.AUTHORIZATION, adminToken));

        mvc.perform(get("/api/v1/users/me").header(HttpHeaders.AUTHORIZATION, userToken))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("A009"));
        mvc.perform(get("/api/v1/users").param("q", "회원").header(HttpHeaders.AUTHORIZATION, userToken))
                .andExpect(jsonPath("$.error.code").value("A009"));
    }

    /**
     * 강퇴된 사번은 본인 확인 없이 다시 신청할 수 있으므로, 다시 승인돼도 강퇴 전에 받은 토큰은 살리지 않는다(#516 리뷰).
     * 옛 토큰은 401 A002로 막히고, 승인 뒤 새로 로그인한 토큰만 쓸 수 있다.
     */
    @Test
    void 다시_승인돼도_강퇴_전에_받은_토큰은_401_A002이고_새로_로그인해야_한다() throws Exception {
        Long id = userRepository.findByEmployeeNo("MU001").orElseThrow().getId();
        mvc.perform(post("/api/v1/users/{id}/remove", id).header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(status().isOk());
        clock.advance(Duration.ofMinutes(1));  // 재신청 · 승인에는 시간이 걸린다
        mvc.perform(post("/api/v1/users/{id}/approve", id).header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(status().isOk());

        mvc.perform(get("/api/v1/users/me").header(HttpHeaders.AUTHORIZATION, userToken))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("A002"));
        String fresh = login("MU001", "user-pw-1");
        mvc.perform(get("/api/v1/users/me").header(HttpHeaders.AUTHORIZATION, fresh)).andExpect(status().isOk());
        // 강퇴되지 않은 관리자의 토큰은 그대로다
        mvc.perform(get("/api/v1/users/me").header(HttpHeaders.AUTHORIZATION, adminToken)).andExpect(status().isOk());
    }

    /** 승인된 회원은 거절하지 않고(강퇴로), 승인 대기 회원은 강퇴하지 않으며(거절로), 관리자는 본인 포함 강퇴할 수 없다. 409 A010. */
    @Test
    void 지금_상태에서_할_수_없는_거절_강퇴는_409_A010() throws Exception {
        signup("MP005", "pending-pw-1", "대기다섯");
        Long pendingId = userRepository.findByEmployeeNo("MP005").orElseThrow().getId();
        Long userId = userRepository.findByEmployeeNo("MU001").orElseThrow().getId();
        Long adminId = userRepository.findByEmployeeNo("MA001").orElseThrow().getId();

        mvc.perform(post("/api/v1/users/{id}/reject", userId).header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.code").value("A010"));
        mvc.perform(post("/api/v1/users/{id}/remove", pendingId).header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.code").value("A010"));
        mvc.perform(post("/api/v1/users/{id}/remove", adminId).header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.code").value("A010"));

        assertThat(userRepository.findByEmployeeNo("MU001").orElseThrow().getStatus()).isEqualTo(UserStatus.APPROVED);
        assertThat(userRepository.findByEmployeeNo("MP005").orElseThrow().getStatus()).isEqualTo(UserStatus.PENDING);
        assertThat(userRepository.findByEmployeeNo("MA001").orElseThrow().getStatus()).isEqualTo(UserStatus.APPROVED);
    }

    @Test
    void 관리자가_아니면_거절과_강퇴를_쓸_수_없고_없는_회원은_404() throws Exception {
        signup("MP006", "pending-pw-1", "대기여섯");
        Long pendingId = userRepository.findByEmployeeNo("MP006").orElseThrow().getId();
        Long userId = userRepository.findByEmployeeNo("MU001").orElseThrow().getId();

        mvc.perform(post("/api/v1/users/{id}/reject", pendingId).header(HttpHeaders.AUTHORIZATION, userToken))
                .andExpect(jsonPath("$.error.code").value("A004"));
        mvc.perform(post("/api/v1/users/{id}/remove", userId).header(HttpHeaders.AUTHORIZATION, userToken))
                .andExpect(jsonPath("$.error.code").value("A004"));
        mvc.perform(post("/api/v1/users/{id}/reject", 999_999L).header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(status().isNotFound());
        mvc.perform(post("/api/v1/users/{id}/remove", 999_999L).header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(status().isNotFound());

        assertThat(userRepository.findByEmployeeNo("MP006").orElseThrow().getStatus()).isEqualTo(UserStatus.PENDING);
        assertThat(userRepository.findByEmployeeNo("MU001").orElseThrow().getStatus()).isEqualTo(UserStatus.APPROVED);
    }

    @Test
    void 상태_값이_잘못되면_400_C001() throws Exception {
        mvc.perform(get("/api/v1/users/members").param("status", "UNKNOWN").header(HttpHeaders.AUTHORIZATION, adminToken))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("C001"));
    }

    private void signup(String employeeNo, String password, String name) throws Exception {
        mvc.perform(post("/api/v1/auth/signup").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"employeeNo\":\"" + employeeNo + "\",\"password\":\"" + password + "\",\"name\":\"" + name + "\"}"))
                .andExpect(status().isCreated());
    }

    private String login(String employeeNo, String password) throws Exception {
        String body = mvc.perform(loginRequest(employeeNo, password))
                .andExpect(status().isOk())
                .andReturn().getResponse().getContentAsString();
        return "Bearer " + JsonPath.read(body, "$.data.accessToken");
    }

    private static RequestBuilder loginRequest(String employeeNo, String password) {
        return post("/api/v1/auth/login").contentType(MediaType.APPLICATION_JSON)
                .content("{\"employeeNo\":\"" + employeeNo + "\",\"password\":\"" + password + "\"}");
    }
}
