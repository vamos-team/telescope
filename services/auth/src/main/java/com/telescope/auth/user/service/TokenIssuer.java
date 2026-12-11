package com.telescope.auth.user.service;

import com.telescope.auth.user.dto.LoginResponse;
import com.telescope.auth.user.dto.UserResponse;
import com.telescope.auth.user.entity.User;
import com.telescope.auth.user.repository.UserRepository;
import com.telescope.common.auth.JwtTokenProvider;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * 액세스 토큰과 리프레시 토큰을 함께 발급한다(로그인 · 재발급, #541).
 *
 * <p>회원 행을 잠그고 승인 상태를 다시 본 뒤 발급한다. 강퇴({@link UserService#remove})도 같은 행을 잠그므로 둘은 한 줄로 선다.
 * 잠그지 않으면 로그인 · 재발급이 상태를 '승인됨'으로 읽은 뒤 강퇴가 토큰을 모두 지우고, 그 뒤에 새 리프레시 토큰이 저장돼
 * 강퇴를 피해 남는다(재승인되면 그 토큰으로 다시 들어옴). 규약은 {@code docs/backend/auth.md} 9장.
 */
@Service
@RequiredArgsConstructor
public class TokenIssuer {

    private final UserRepository userRepository;
    private final JwtTokenProvider tokenProvider;
    private final RefreshTokenService refreshTokenService;

    /**
     * 로그인한 회원에게 토큰을 발급한다.
     *
     * @throws BusinessException 회원이 없으면 {@code A011}, 승인됨이 아니면 {@code A007} · {@code A008} · {@code A009}
     */
    @Transactional
    public LoginResponse issue(Long userId) {
        User user = lockApproved(userId);
        return response(user, refreshTokenService.issue(user.getId()));
    }

    /**
     * 쓴 리프레시 토큰을 이어 새 토큰을 발급한다(재발급).
     *
     * @throws BusinessException {@link #issue}와 같고, 토큰을 쓴 뒤 그 로그인이 폐기됐어도 {@code A011}
     */
    @Transactional
    public LoginResponse reissue(RefreshTokenService.Consumed used) {
        User user = lockApproved(used.userId());
        return response(user, refreshTokenService.issueNext(used));
    }

    private User lockApproved(Long userId) {
        User user = userRepository.findByIdForUpdate(userId)
                .orElseThrow(() -> new BusinessException(ErrorCode.REFRESH_TOKEN_INVALID));
        requireApproved(user);
        return user;
    }

    private LoginResponse response(User user, RefreshTokenService.Issued refresh) {
        return LoginResponse.of(tokenProvider.issue(user.getId(), user.getRole().name()), refresh, UserResponse.from(user));
    }

    /** 승인됨이 아니면 막는다. 상태별 코드는 switch 식으로 골라, 상태가 늘면 case를 빠뜨렸을 때 컴파일 오류가 난다 */
    static void requireApproved(User user) {
        if (!user.isApproved()) {
            throw new BusinessException(switch (user.getStatus()) {
                case PENDING -> ErrorCode.ACCOUNT_PENDING_APPROVAL;
                case REJECTED -> ErrorCode.ACCOUNT_REJECTED;
                case REMOVED -> ErrorCode.ACCOUNT_REMOVED;
                case APPROVED -> throw new IllegalStateException("승인된 계정은 위에서 걸렀다");
            });
        }
    }
}
