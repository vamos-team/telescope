package com.telescope.auth.user.service;

import com.telescope.common.auth.JwtProperties;
import com.telescope.common.auth.JwtTokenProvider;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.exception.RetryAfterException;
import com.telescope.auth.user.dto.LoginRequest;
import com.telescope.auth.user.dto.LoginResponse;
import com.telescope.auth.user.dto.RefreshRequest;
import com.telescope.auth.user.dto.SignupRequest;
import com.telescope.auth.user.dto.UserResponse;
import com.telescope.auth.user.entity.User;
import com.telescope.auth.user.entity.UserRole;
import com.telescope.auth.user.entity.UserStatus;
import com.telescope.auth.user.repository.UserRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.EnumSource;
import org.mockito.ArgumentCaptor;
import org.mockito.Mockito;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.test.util.ReflectionTestUtils;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/** 로그인(A001, 타이밍 방어, 실패 잠금 연결)과 회원가입(역할 고정, 중복 A005)을 확인한다. */
class AuthServiceTest {

    /** 재신청 시각(#535)을 확인하려고 고정한다 */
    static final Clock CLOCK = Clock.fixed(Instant.parse("2026-12-07T01:00:00Z"), ZoneOffset.UTC);

    UserRepository userRepository = Mockito.mock(UserRepository.class);
    // 테스트 속도를 위해 해시 강도를 최소로 둔다
    PasswordEncoder passwordEncoder = Mockito.spy(new BCryptPasswordEncoder(4));
    JwtTokenProvider tokenProvider = new JwtTokenProvider(
            new JwtProperties("unit-test-jwt-secret-key-0123456789abcdef", Duration.ofHours(1)), Clock.systemUTC());
    LoginAttemptService loginAttemptService = Mockito.mock(LoginAttemptService.class);
    static final java.util.UUID FAMILY = java.util.UUID.randomUUID();
    RefreshTokenService refreshTokenService = Mockito.mock(RefreshTokenService.class);
    TokenIssuer tokenIssuer = new TokenIssuer(userRepository, tokenProvider, refreshTokenService);
    AuthService authService;
    User kim;

    @BeforeEach
    void setUp() {
        authService = new AuthService(userRepository, passwordEncoder, tokenIssuer,
                new AdminProperties(" A0001 ", "admin-password", null, null), loginAttemptService, refreshTokenService, CLOCK);
        when(refreshTokenService.issue(any())).thenReturn(new RefreshTokenService.Issued("refresh-1", 1_209_600));
        kim = User.create("E1001", passwordEncoder.encode("pw-1234"), "김예산", "재무팀", "재무기획", UserRole.ADMIN);
        ReflectionTestUtils.setField(kim, "id", 7L);
        when(userRepository.findByEmployeeNo("E1001")).thenReturn(Optional.of(kim));
        // 발급할 때는 회원 행을 잠그고 다시 읽는다(TokenIssuer)
        when(userRepository.findByIdForUpdate(7L)).thenReturn(Optional.of(kim));
        when(userRepository.findByEmployeeNo("NONE")).thenReturn(Optional.empty());
    }

    @Test
    void 맞는_사번과_비밀번호면_토큰과_사용자를_돌려준다() {
        LoginResponse response = authService.login(new LoginRequest(" E1001 ", "pw-1234"));

        assertThat(response.tokenType()).isEqualTo("Bearer");
        assertThat(response.expiresIn()).isEqualTo(3600);
        assertThat(response.user().id()).isEqualTo(7L);
        assertThat(response.user().role()).isEqualTo("ADMIN");
        assertThat(tokenProvider.authenticate(response.accessToken()).role()).isEqualTo("ADMIN");
        assertThat(tokenProvider.authenticate(response.accessToken()).id()).isEqualTo(7L);
        // 리프레시 토큰도 함께 준다(#541)
        assertThat(response.refreshToken()).isEqualTo("refresh-1");
        assertThat(response.refreshExpiresIn()).isEqualTo(1_209_600);
        verify(refreshTokenService).issue(7L);
    }

    @Test
    void 리프레시_토큰으로_재발급하면_지금_역할로_새_토큰을_준다() {
        RefreshTokenService.Consumed used = new RefreshTokenService.Consumed(7L, FAMILY);
        when(refreshTokenService.consume("old")).thenReturn(used);
        when(refreshTokenService.issueNext(used)).thenReturn(new RefreshTokenService.Issued("refresh-2", 1_209_600));

        LoginResponse response = authService.refresh(new RefreshRequest("old"));

        assertThat(tokenProvider.authenticate(response.accessToken()).id()).isEqualTo(7L);
        assertThat(tokenProvider.authenticate(response.accessToken()).role()).isEqualTo("ADMIN");
        assertThat(response.refreshToken()).isEqualTo("refresh-2");
    }

    @ParameterizedTest
    @EnumSource(value = UserStatus.class, names = {"PENDING", "REJECTED", "REMOVED"})
    void 승인됨이_아니면_리프레시_토큰이_맞아도_로그인과_같은_코드로_막는다(UserStatus status) {
        ReflectionTestUtils.setField(kim, "status", status);
        when(refreshTokenService.consume("old")).thenReturn(new RefreshTokenService.Consumed(7L, FAMILY));

        assertError(() -> authService.refresh(new RefreshRequest("old")), switch (status) {
            case PENDING -> ErrorCode.ACCOUNT_PENDING_APPROVAL;
            case REJECTED -> ErrorCode.ACCOUNT_REJECTED;
            default -> ErrorCode.ACCOUNT_REMOVED;
        });
        verify(refreshTokenService, never()).issueNext(any());
    }

    @Test
    void 리프레시_토큰의_회원이_없으면_A011() {
        when(refreshTokenService.consume("old")).thenReturn(new RefreshTokenService.Consumed(99L, FAMILY));
        when(userRepository.findByIdForUpdate(99L)).thenReturn(Optional.empty());

        assertError(() -> authService.refresh(new RefreshRequest("old")), ErrorCode.REFRESH_TOKEN_INVALID);
    }

    @Test
    void 비밀번호를_확인한_뒤_발급_전에_강퇴되면_잠근_행으로_다시_보고_A009() {
        User removed = User.create("E1001", kim.getPasswordHash(), "김예산", null, null, UserRole.USER);
        ReflectionTestUtils.setField(removed, "id", 7L);
        ReflectionTestUtils.setField(removed, "status", UserStatus.REMOVED);
        when(userRepository.findByIdForUpdate(7L)).thenReturn(Optional.of(removed));

        assertError(() -> authService.login(new LoginRequest("E1001", "pw-1234")), ErrorCode.ACCOUNT_REMOVED);
        verify(refreshTokenService, never()).issue(any());
    }

    @Test
    void 비밀번호가_틀리면_A001() {
        assertLoginFailed(new LoginRequest("E1001", "wrong"));
    }

    @Test
    void 없는_사번이면_A001이고_비밀번호_비교도_한다() {
        assertLoginFailed(new LoginRequest("NONE", "pw-1234"));

        // 사번이 없을 때도 해시 비교를 해야 응답 시간으로 사번 존재 여부를 알 수 없다
        verify(passwordEncoder).matches(eq("pw-1234"), anyString());
    }

    @Test
    void 비밀번호가_72바이트를_넘으면_A001() {
        assertLoginFailed(new LoginRequest("E1001", "가".repeat(25)));
    }

    @Test
    void 회원가입하면_USER_승인_대기로_저장하고_토큰은_주지_않는다() {
        when(userRepository.saveAndFlush(any(User.class))).thenAnswer(invocation -> {
            User saved = invocation.getArgument(0);
            ReflectionTestUtils.setField(saved, "id", 11L);
            return saved;
        });

        UserResponse response = authService.signup(
                new SignupRequest(" E2001 ", "password-1", " 박신규 ", " ", "재무기획"));

        ArgumentCaptor<User> captor = ArgumentCaptor.forClass(User.class);
        verify(userRepository).saveAndFlush(captor.capture());
        User saved = captor.getValue();
        assertThat(saved.getEmployeeNo()).isEqualTo("E2001");
        assertThat(saved.getName()).isEqualTo("박신규");
        assertThat(saved.getDept()).isNull();
        assertThat(saved.getJob()).isEqualTo("재무기획");
        assertThat(saved.getRole()).isEqualTo(UserRole.USER);
        assertThat(saved.getStatus()).isEqualTo(UserStatus.PENDING);
        assertThat(saved.getPasswordHash()).isNotEqualTo("password-1");
        assertThat(passwordEncoder.matches("password-1", saved.getPasswordHash())).isTrue();

        assertThat(response.id()).isEqualTo(11L);
        assertThat(response.role()).isEqualTo("USER");
        assertThat(response.status()).isEqualTo("PENDING");
    }

    @Test
    void 승인_대기_계정은_비밀번호가_맞으면_A007이고_토큰을_주지_않는다() {
        User pending = User.signUp("P1001", passwordEncoder.encode("pw-1234"), "대기", null, null);
        when(userRepository.findByEmployeeNo("P1001")).thenReturn(Optional.of(pending));

        assertError(() -> authService.login(new LoginRequest("P1001", "pw-1234")), ErrorCode.ACCOUNT_PENDING_APPROVAL);
        // 비밀번호는 맞았으므로 실패로 세지 않는다
        verify(loginAttemptService).reset("P1001");
        verify(loginAttemptService, never()).recordFailure(anyString());
    }

    @Test
    void 승인_대기_계정도_비밀번호가_틀리면_다른_계정과_같은_A001이다() {
        User pending = User.signUp("P1001", passwordEncoder.encode("pw-1234"), "대기", null, null);
        when(userRepository.findByEmployeeNo("P1001")).thenReturn(Optional.of(pending));

        // 비밀번호를 모르는 사람은 승인 대기 여부를 알 수 없어야 한다
        assertLoginFailed(new LoginRequest("P1001", "wrong"));
    }

    @Test
    void 관리자로_지정할_사번으로는_가입할_수_없고_A005() {
        authService = new AuthService(userRepository, passwordEncoder, tokenIssuer,
                new AdminProperties(null, null, null, java.util.List.of(" M2001 ")), loginAttemptService, refreshTokenService, CLOCK);

        assertError(() -> authService.signup(new SignupRequest("M2001", "password-1", "선점", null, null)),
                ErrorCode.EMPLOYEE_NO_DUPLICATED);
        verify(userRepository, never()).saveAndFlush(any());
    }

    @Test
    void 이미_있는_사번으로_가입하면_A005이고_저장하지_않는다() {
        // E1001은 승인된 계정이다
        assertError(() -> authService.signup(new SignupRequest("E1001", "password-1", "중복", null, null)),
                ErrorCode.EMPLOYEE_NO_DUPLICATED);
        verify(userRepository, never()).saveAndFlush(any());
        assertThat(kim.getName()).isEqualTo("김예산");
    }

    @Test
    void 승인_대기_사번으로_다시_가입하면_A005이고_덮지_않는다() {
        User pending = User.signUp("P1001", passwordEncoder.encode("pw-1234"), "대기", null, null);
        when(userRepository.findByEmployeeNo("P1001")).thenReturn(Optional.of(pending));

        assertError(() -> authService.signup(new SignupRequest("P1001", "password-1", "다른사람", null, null)),
                ErrorCode.EMPLOYEE_NO_DUPLICATED);
        assertThat(pending.getName()).isEqualTo("대기");
    }

    @ParameterizedTest
    @EnumSource(value = UserStatus.class, names = {"REJECTED", "REMOVED"})
    void 거절_강퇴된_사번으로_다시_가입하면_같은_행을_덮고_승인_대기로_되돌린다(UserStatus status) {
        User old = User.create("R1001", passwordEncoder.encode("old-pw-1"), "예전이름", "예전팀", "예전직무", UserRole.USER);
        ReflectionTestUtils.setField(old, "id", 21L);
        ReflectionTestUtils.setField(old, "status", status);
        when(userRepository.findByEmployeeNo("R1001")).thenReturn(Optional.of(old));

        UserResponse response = authService.signup(new SignupRequest(" R1001 ", "new-pw-1", " 새이름 ", " ", "새직무"));

        // 새 행을 만들지 않고 같은 ID를 쓴다(예전 캔버스·메모의 작성자 연결 유지)
        verify(userRepository, never()).saveAndFlush(any());
        assertThat(response.id()).isEqualTo(21L);
        assertThat(response.status()).isEqualTo("PENDING");
        assertThat(old.getStatus()).isEqualTo(UserStatus.PENDING);
        assertThat(old.getName()).isEqualTo("새이름");
        assertThat(old.getDept()).isNull();
        assertThat(old.getJob()).isEqualTo("새직무");
        assertThat(passwordEncoder.matches("new-pw-1", old.getPasswordHash())).isTrue();
        // 관리자가 처음 가입과 구분하도록 재신청 시각을 남긴다(#535)
        assertThat(old.getReappliedAt()).isEqualTo(LocalDateTime.of(2026, 12, 7, 1, 0));
    }

    @ParameterizedTest
    @CsvSource({"REJECTED, ACCOUNT_REJECTED", "REMOVED, ACCOUNT_REMOVED"})
    void 거절_강퇴된_계정은_비밀번호가_맞으면_상태_코드로_알리고_토큰을_주지_않는다(UserStatus status, ErrorCode code) {
        User user = User.create("R2001", passwordEncoder.encode("pw-1234"), "내보냄", null, null, UserRole.USER);
        ReflectionTestUtils.setField(user, "status", status);
        when(userRepository.findByEmployeeNo("R2001")).thenReturn(Optional.of(user));

        assertError(() -> authService.login(new LoginRequest("R2001", "pw-1234")), code);
        // 비밀번호를 모르는 사람에게는 다른 계정과 같은 A001이다
        assertLoginFailed(new LoginRequest("R2001", "wrong"));
    }

    @Test
    void 관리자_사번으로는_가입할_수_없고_A005() {
        // 시드 전에 일반 사용자가 관리자 사번을 먼저 차지하면 관리자가 생기지 않는다
        assertError(() -> authService.signup(new SignupRequest(" A0001 ", "password-1", "선점", null, null)),
                ErrorCode.EMPLOYEE_NO_DUPLICATED);
        verify(userRepository, never()).saveAndFlush(any());
    }

    @Test
    void 동시에_같은_사번으로_가입해_고유_제약에_걸려도_A005() {
        when(userRepository.saveAndFlush(any(User.class))).thenThrow(new DataIntegrityViolationException("dup"));

        assertError(() -> authService.signup(new SignupRequest("E3001", "password-1", "동시", null, null)),
                ErrorCode.EMPLOYEE_NO_DUPLICATED);
    }

    @Test
    void 로그인에_성공하면_연속_실패_횟수를_되돌리고_실패로_세지_않는다() {
        authService.login(new LoginRequest(" E1001 ", "pw-1234"));

        verify(loginAttemptService).checkNotLocked("E1001");
        verify(loginAttemptService).reset("E1001");
        verify(loginAttemptService, never()).recordFailure(anyString());
    }

    @Test
    void 비밀번호가_틀리면_공백을_뺀_사번으로_실패를_센다() {
        assertLoginFailed(new LoginRequest(" E1001 ", "wrong"));

        verify(loginAttemptService).recordFailure("E1001");
        verify(loginAttemptService, never()).reset(anyString());
    }

    @Test
    void 없는_사번과_72바이트를_넘는_비밀번호도_실패로_센다() {
        assertLoginFailed(new LoginRequest("NONE", "pw-1234"));
        assertLoginFailed(new LoginRequest("E1001", "가".repeat(25)));

        verify(loginAttemptService).recordFailure("NONE");
        verify(loginAttemptService).recordFailure("E1001");
    }

    @Test
    void 잠겨_있으면_비밀번호를_비교하지_않고_A006을_그대로_던진다() {
        doThrow(new RetryAfterException(ErrorCode.LOGIN_LOCKED, 600)).when(loginAttemptService).checkNotLocked("E1001");

        assertError(() -> authService.login(new LoginRequest("E1001", "pw-1234")), ErrorCode.LOGIN_LOCKED);
        verify(passwordEncoder, never()).matches(anyString(), anyString());
        verify(loginAttemptService, never()).recordFailure(anyString());
        verify(loginAttemptService, never()).reset(anyString());
    }

    private void assertLoginFailed(LoginRequest request) {
        assertError(() -> authService.login(request), ErrorCode.LOGIN_FAILED);
    }

    private static void assertError(org.assertj.core.api.ThrowableAssert.ThrowingCallable call, ErrorCode code) {
        assertThatThrownBy(call).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(code));
    }
}
