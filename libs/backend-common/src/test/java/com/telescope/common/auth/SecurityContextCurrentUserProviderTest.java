package com.telescope.common.auth;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

class SecurityContextCurrentUserProviderTest {

    SecurityContextCurrentUserProvider provider = new SecurityContextCurrentUserProvider();

    @AfterEach
    void clear() {
        SecurityContextHolder.clearContext();
    }

    private static void login(String role) {
        SecurityContextHolder.getContext().setAuthentication(
                new UsernamePasswordAuthenticationToken(new AuthenticatedUser(7L, role, null), null, List.of()));
    }

    @Test
    void 토큰의_역할이_ADMIN이면_관리자다() {
        login("ADMIN");
        assertThat(provider.isAdmin()).isTrue();
        assertThat(provider.currentUserId()).isEqualTo(7L);
    }

    @Test
    void USER이거나_인증_정보가_없으면_관리자가_아니다() {
        login("USER");
        assertThat(provider.isAdmin()).isFalse();

        SecurityContextHolder.clearContext();
        assertThat(provider.isAdmin()).isFalse();
    }

    @Test
    void 역할을_모르는_구현은_관리자가_아니다() {
        CurrentUserProvider lambda = () -> 1L;
        assertThat(lambda.isAdmin()).isFalse();
    }
}
