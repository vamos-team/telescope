package com.telescope.common.auth;

/**
 * 토큰이 유효해도 회원이 지금 서비스를 쓸 수 있는지(승인됨인지) 확인한다(#516).
 *
 * <p>토큰은 만료(기본 1시간)까지 유효하고 서비스들은 토큰만 검증하므로, 강퇴된 회원도 이미 받은 토큰으로 계속 쓸 수 있다.
 * HTTP 인증 필터({@link JwtAuthenticationFilter})와 STOMP 인증({@link StompAuthChannelInterceptor})이 토큰 검증 뒤에 이 검사를 부른다.
 *
 * <p>구현: auth는 DB를 직접 보고, canvas · research는 auth 내부 API를 짧은 캐시와 함께 부른다({@link HttpAccountStatusGuard}).
 * 규약은 {@code docs/backend/auth.md} 8장.
 */
public interface AccountStatusGuard {

    /** 검사하지 않는다. auth 주소가 없거나 검사를 끈 설정(테스트 등)에서만 쓴다. */
    AccountStatusGuard NONE = userId -> { };

    /**
     * 회원이 지금 서비스를 쓸 수 있는지 확인한다.
     *
     * @throws com.telescope.common.exception.BusinessException 승인됨이 아니면(강퇴 · 재신청 대기 등) {@code A009}(403),
     *                                                          회원이 없으면 {@code A002}(401)
     */
    void check(Long userId);
}
