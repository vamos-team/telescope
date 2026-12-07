package com.telescope.auth.user.service;

import com.telescope.common.auth.JwtTokenProvider;
import com.telescope.common.auth.PasswordPolicy;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.auth.user.dto.LoginRequest;
import com.telescope.auth.user.dto.LoginResponse;
import com.telescope.auth.user.dto.RefreshRequest;
import com.telescope.auth.user.dto.SignupRequest;
import com.telescope.auth.user.dto.UserResponse;
import com.telescope.auth.user.entity.User;
import com.telescope.auth.user.repository.UserRepository;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.Optional;

/** 회원가입, 사번·비밀번호 로그인과 액세스 토큰 발급. */
@Service
public class AuthService {

    private final UserRepository userRepository;
    private final PasswordEncoder passwordEncoder;
    private final JwtTokenProvider tokenProvider;
    private final AdminProperties adminProperties;
    private final LoginAttemptService loginAttemptService;
    private final RefreshTokenService refreshTokenService;

    /** 없는 사번일 때도 비교할 해시. 사번이 있을 때와 응답 시간이 같아야 사번 존재 여부를 추측할 수 없다. */
    private final String dummyHash;

    public AuthService(UserRepository userRepository, PasswordEncoder passwordEncoder, JwtTokenProvider tokenProvider,
                       AdminProperties adminProperties, LoginAttemptService loginAttemptService,
                       RefreshTokenService refreshTokenService) {
        this.userRepository = userRepository;
        this.passwordEncoder = passwordEncoder;
        this.tokenProvider = tokenProvider;
        this.adminProperties = adminProperties;
        this.loginAttemptService = loginAttemptService;
        this.refreshTokenService = refreshTokenService;
        this.dummyHash = passwordEncoder.encode("dummy-password-for-timing");
    }

    /**
     * 사번과 비밀번호를 확인하고 토큰을 발급한다. 권한: 누구나(인증 전).
     *
     * <p>같은 사번으로 연속해서 정해진 횟수(기본 5)만큼 틀리면 정해진 시간(기본 10분) 동안 잠근다.
     * 없는 사번도 같은 방식으로 센다(#164, docs/backend/auth.md).
     *
     * <p>트랜잭션을 걸지 않는다. 실패 기록은 {@link LoginAttemptService}가 따로 커밋해야 하고,
     * 이 메서드가 트랜잭션을 잡고 있으면 실패 기록이 커넥션을 하나 더 쓰게 된다.
     *
     * <p>승인 대기 계정(#228)과 거절·강퇴 계정(#515)은 비밀번호가 맞을 때만 상태 코드로 알린다. 비밀번호가 틀리면 다른 계정과 같은
     * {@code A001}이라, 비밀번호를 모르는 사람은 승인 대기 여부를 알 수 없다.
     *
     * @throws BusinessException 사번이 없거나 비밀번호가 틀리면 {@code A001}. 무엇이 틀렸는지 구분하지 않는다.
     *                           잠겨 있으면 {@code A006}(429, {@code Retry-After})이며 비밀번호를 비교하지 않는다.
     *                           비밀번호는 맞지만 승인 대기면 {@code A007}, 거절됐으면 {@code A008}, 강퇴됐으면 {@code A009}(모두 403)
     */
    public LoginResponse login(LoginRequest request) {
        String employeeNo = request.employeeNo().trim();
        loginAttemptService.checkNotLocked(employeeNo);
        // BCrypt 상한을 넘으면 인코더가 예외를 던지므로 비교 전에 실패로 처리한다
        if (PasswordPolicy.exceedsMaxBytes(request.password())) {
            throw loginFailed(employeeNo);
        }
        Optional<User> found = userRepository.findByEmployeeNo(employeeNo);
        boolean matches = passwordEncoder.matches(request.password(), found.map(User::getPasswordHash).orElse(dummyHash));
        if (found.isEmpty() || !matches) {
            throw loginFailed(employeeNo);
        }
        loginAttemptService.reset(employeeNo);
        User user = found.get();
        requireApproved(user);
        return issueTokens(user);
    }

    /**
     * 리프레시 토큰으로 새 액세스 토큰과 새 리프레시 토큰을 받는다(#541). 쓴 리프레시 토큰은 폐기된다. 권한: 누구나(리프레시 토큰으로 확인).
     *
     * <p>역할은 지금 DB 값으로 새로 담는다. 관리자로 올려진 사람은 다시 로그인하지 않아도 재발급 때 반영된다.
     *
     * @throws BusinessException 리프레시 토큰이 없거나 만료 · 이미 썼으면, 또는 회원이 없으면 {@code A011}.
     *                           승인됨이 아니면 로그인과 같이 {@code A007} · {@code A008} · {@code A009}(이때도 쓴 토큰은 폐기된다)
     */
    public LoginResponse refresh(RefreshRequest request) {
        Long userId = refreshTokenService.consume(request.refreshToken());
        User user = userRepository.findById(userId)
                .orElseThrow(() -> new BusinessException(ErrorCode.REFRESH_TOKEN_INVALID));
        requireApproved(user);
        return issueTokens(user);
    }

    /** 리프레시 토큰을 폐기한다(#541). 없거나 이미 폐기됐어도 성공으로 본다. 액세스 토큰은 만료까지 남으므로 화면이 버린다. */
    public void logout(RefreshRequest request) {
        refreshTokenService.revoke(request.refreshToken());
    }

    /** 승인됨이 아니면 막는다. 상태별 코드는 switch 식으로 골라, 상태가 늘면 case를 빠뜨렸을 때 컴파일 오류가 난다 */
    private static void requireApproved(User user) {
        if (!user.isApproved()) {
            throw new BusinessException(switch (user.getStatus()) {
                case PENDING -> ErrorCode.ACCOUNT_PENDING_APPROVAL;
                case REJECTED -> ErrorCode.ACCOUNT_REJECTED;
                case REMOVED -> ErrorCode.ACCOUNT_REMOVED;
                case APPROVED -> throw new IllegalStateException("승인된 계정은 위에서 걸렀다");
            });
        }
    }

    private LoginResponse issueTokens(User user) {
        return LoginResponse.of(tokenProvider.issue(user.getId(), user.getRole().name()),
                refreshTokenService.issue(user.getId()), UserResponse.from(user));
    }

    /** 실패를 센 뒤 던질 {@code A001}을 만든다. 이번 실패로 잠겨도 이번 응답은 {@code A001}이고 다음 시도부터 {@code A006}이다. */
    private BusinessException loginFailed(String employeeNo) {
        loginAttemptService.recordFailure(employeeNo);
        return new BusinessException(ErrorCode.LOGIN_FAILED);
    }

    /**
     * 회원가입한다. 역할은 항상 {@code USER}이고 승인 대기로 저장하며 토큰은 주지 않는다(#228).
     * 거절·강퇴된 사번이면 같은 행을 새 비밀번호·이름·부서·직무로 덮고 승인 대기로 되돌린다(#515, 재신청).
     * 관리자가 승인한 뒤 로그인할 수 있다. 권한: 누구나(인증 전).
     *
     * @throws BusinessException 이미 있는 사번이거나 관리자로 정해 둔 사번({@code ADMIN_EMPLOYEE_NO},
     *                           {@code ADMIN_PROMOTE_EMPLOYEE_NOS})이면 {@code A005}. 관리자 사번인지 드러내지 않으려고 같은 코드를 쓴다
     */
    @Transactional
    public UserResponse signup(SignupRequest request) {
        String employeeNo = request.employeeNo().trim();
        if (adminProperties.isAdminEmployeeNo(employeeNo)) {
            throw new BusinessException(ErrorCode.EMPLOYEE_NO_DUPLICATED);
        }
        String passwordHash = passwordEncoder.encode(request.password());
        String name = request.name().trim();
        Optional<User> existing = userRepository.findByEmployeeNo(employeeNo);
        if (existing.isPresent()) {
            User user = existing.get();
            // 거절·강퇴된 사번은 같은 행을 새 정보로 덮어 다시 승인 대기로 둔다(#515). 그 밖은 이미 쓰는 사번이다
            if (!user.getStatus().canReapply()) {
                throw new BusinessException(ErrorCode.EMPLOYEE_NO_DUPLICATED);
            }
            user.reapply(passwordHash, name, blankToNull(request.dept()), blankToNull(request.job()));
            return UserResponse.from(user);
        }
        User user = User.signUp(employeeNo, passwordHash, name, blankToNull(request.dept()), blankToNull(request.job()));
        try {
            // 동시에 같은 사번으로 가입하면 위 확인을 둘 다 통과할 수 있다. 고유 제약 위반을 같은 오류로 바꾼다
            user = userRepository.saveAndFlush(user);
        } catch (DataIntegrityViolationException e) {
            throw new BusinessException(ErrorCode.EMPLOYEE_NO_DUPLICATED);
        }
        return UserResponse.from(user);
    }

    private static String blankToNull(String value) {
        return value == null || value.isBlank() ? null : value.trim();
    }
}
