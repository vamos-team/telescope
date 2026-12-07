package com.telescope.auth.user.security;

import com.telescope.auth.user.entity.User;
import com.telescope.auth.user.repository.UserRepository;
import com.telescope.common.auth.AccountStatusGuard;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

/**
 * auth의 회원 상태 검사(#516). 회원 테이블이 이 서비스에 있으므로 캐시 없이 요청마다 DB를 본다.
 * 이 빈이 있으면 공통 설정의 HTTP 구현은 빠진다({@code AuthConfig}).
 */
@Component
@RequiredArgsConstructor
public class UserAccountStatusGuard implements AccountStatusGuard {

    private final UserRepository userRepository;

    @Override
    public void check(Long userId) {
        User user = userRepository.findById(userId)
                .orElseThrow(() -> new BusinessException(ErrorCode.UNAUTHENTICATED));
        if (!user.isApproved()) {
            throw new BusinessException(ErrorCode.ACCOUNT_REMOVED);
        }
    }
}
