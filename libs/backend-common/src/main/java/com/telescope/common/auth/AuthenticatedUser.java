package com.telescope.common.auth;

import java.time.Instant;

/**
 * 검증된 액세스 토큰이 가리키는 사용자. HTTP 요청의 인증 정보({@code SecurityContext})에 담긴다.
 *
 * @param id       사용자 숫자 ID
 * @param role     서비스 전체 역할({@code ADMIN} / {@code USER}). 토큰을 발급할 때의 값이다
 * @param issuedAt 토큰 발급 시각({@code iat}, 초 단위). 강퇴 전에 받은 토큰을 가려낼 때 쓴다(#516). 모르면 {@code null}
 */
public record AuthenticatedUser(Long id, String role, Instant issuedAt) {
}
