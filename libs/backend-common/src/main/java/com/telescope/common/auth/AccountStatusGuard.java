package com.telescope.common.auth;

import java.time.Instant;
import java.time.temporal.ChronoUnit;

/**
 * 토큰이 유효해도 회원이 지금 서비스를 쓸 수 있는지(승인됨인지) 확인한다(#516).
 *
 * <p>토큰은 만료(기본 1시간)까지 유효하고 서비스들은 토큰만 검증하므로, 강퇴된 회원도 이미 받은 토큰으로 계속 쓸 수 있다.
 * HTTP 인증 필터({@link JwtAuthenticationFilter})와 STOMP 인증({@link StompAuthChannelInterceptor})이 토큰 검증 뒤에 이 검사를 부른다.
 *
 * <p>강퇴 전에 받은 토큰은 다시 승인돼도 살리지 않는다. 강퇴된 사번은 본인 확인 없이 다시 신청할 수 있어,
 * 승인 뒤 옛 토큰이 살아나면 강퇴 전 사용자가 그대로 들어온다.
 *
 * <p>구현: auth는 DB를 직접 보고, canvas · research는 auth 내부 API를 짧은 캐시와 함께 부른다({@link HttpAccountStatusGuard}).
 * 규약은 {@code docs/backend/auth.md} 8장.
 */
public interface AccountStatusGuard {

    /** 검사하지 않는다. auth 주소가 없거나 검사를 끈 설정(테스트 등)에서만 쓴다. */
    AccountStatusGuard NONE = (userId, issuedAt) -> { };

    /**
     * 회원이 지금 서비스를 쓸 수 있는지 확인한다.
     *
     * @param userId   토큰의 사용자 ID
     * @param issuedAt 토큰 발급 시각({@code iat}). {@code null}이면 강퇴 전 토큰인지는 보지 않는다
     * @throws com.telescope.common.exception.BusinessException 승인됨이 아니면(강퇴 · 재신청 대기 등) {@code A009}(403),
     *                                                          회원이 없거나 강퇴 전에 받은 토큰이면 {@code A002}(401)
     */
    void check(Long userId, Instant issuedAt);

    /**
     * 강퇴 전에 받은 토큰인지. {@code iat}는 초 단위라 강퇴와 같은 초에 받은 토큰도 강퇴 전으로 본다.
     * 강퇴 뒤 새 토큰은 재신청 · 승인을 거쳐야 받을 수 있어 같은 초에 나오지 않는다.
     */
    static boolean issuedBeforeRemoval(Instant issuedAt, Instant removedAt) {
        return issuedAt != null && removedAt != null && !issuedAt.isAfter(removedAt.truncatedTo(ChronoUnit.SECONDS));
    }
}
