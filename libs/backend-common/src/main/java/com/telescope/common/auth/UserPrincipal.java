package com.telescope.common.auth;

import java.security.Principal;
import java.time.Instant;

/**
 * WebSocket 세션에 붙는 인증된 사용자. 이름은 사용자 ID 문자열이라 {@code convertAndSendToUser}가 이 값으로 보낸다.
 *
 * @param id       사용자 숫자 ID
 * @param issuedAt 연결할 때 쓴 토큰의 발급 시각({@code iat}). 연결 뒤 프레임에서도 강퇴 전 토큰인지 본다(#516). 모르면 {@code null}
 */
public record UserPrincipal(Long id, Instant issuedAt) implements Principal {

    /** 발급 시각을 모르는 사용자(테스트 등). */
    public UserPrincipal(Long id) {
        this(id, null);
    }

    /** 개인 알림 주소({@code /user/queue/...})를 찾을 때 쓰는 이름. 사용자 ID 문자열이다. */
    @Override
    public String getName() {
        return String.valueOf(id);
    }
}
