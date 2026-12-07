package com.telescope.common.auth;

import com.telescope.common.exception.BusinessException;
import lombok.RequiredArgsConstructor;
import org.springframework.messaging.Message;
import org.springframework.messaging.MessageChannel;
import org.springframework.messaging.MessageDeliveryException;
import org.springframework.messaging.simp.stomp.StompCommand;
import org.springframework.messaging.simp.stomp.StompHeaderAccessor;
import org.springframework.messaging.support.ChannelInterceptor;
import org.springframework.messaging.support.MessageHeaderAccessor;
import org.springframework.stereotype.Component;

import java.time.Instant;

/**
 * STOMP 연결 인증. {@code CONNECT} 프레임의 {@code Authorization: Bearer {token}} 헤더로 사용자를 정하고 세션에 붙인다.
 * 토큰을 주소(쿼리)로 받지 않는다(로그 노출 방지). 연결 뒤의 프레임은 인증된 사용자가 있어야만 통과한다.
 * 연결 · 구독 · 보내기마다 회원 상태({@link AccountStatusGuard})도 확인해 강퇴된 회원({@code A009})과 강퇴 전 토큰({@code A002})을 막는다(#516).
 */
@Component
@RequiredArgsConstructor
public class StompAuthChannelInterceptor implements ChannelInterceptor {

    private final AccessTokenVerifier verifier;
    private final AccountStatusGuard accountStatusGuard;

    /**
     * 들어오는 프레임을 인증한다. {@code CONNECT}·{@code STOMP}면 토큰을 검증해 사용자를 붙이고, 그 밖의 프레임은 사용자가 없으면 막는다.
     *
     * @throws MessageDeliveryException 인증 실패. 화면은 STOMP {@code ERROR} 프레임을 받는다
     */
    @Override
    public Message<?> preSend(Message<?> message, MessageChannel channel) {
        StompHeaderAccessor accessor = MessageHeaderAccessor.getAccessor(message, StompHeaderAccessor.class);
        if (accessor == null || accessor.getCommand() == null) {
            return message;
        }
        // STOMP 1.2는 STOMP 명령을 CONNECT와 같게 다룬다
        if (accessor.getCommand() == StompCommand.CONNECT || accessor.getCommand() == StompCommand.STOMP) {
            AuthenticatedUser user = verify(accessor.getFirstNativeHeader("Authorization"));
            checkAccount(user.id(), user.issuedAt());
            accessor.setUser(new UserPrincipal(user.id(), user.issuedAt()));
            return message;
        }
        if (accessor.getCommand() == StompCommand.DISCONNECT) {
            return message;
        }
        if (!(accessor.getUser() instanceof UserPrincipal user)) {
            throw new MessageDeliveryException("A002 인증이 필요합니다.");
        }
        // 연결한 뒤 강퇴된 회원의 구독 · 보내기를 막는다(#516). 결과를 잠깐 기억하므로 커서처럼 잦은 프레임도 auth를 매번 부르지 않는다
        checkAccount(user.id(), user.issuedAt());
        return message;
    }

    private void checkAccount(Long userId, Instant issuedAt) {
        try {
            accountStatusGuard.check(userId, issuedAt);
        } catch (BusinessException e) {
            throw new MessageDeliveryException(e.getErrorCode().getCode() + " " + e.getMessage());
        }
    }

    private AuthenticatedUser verify(String header) {
        String token = BearerToken.extract(header);
        if (token == null) {
            throw new MessageDeliveryException("A002 인증이 필요합니다.");
        }
        try {
            return verifier.authenticate(token);
        } catch (BusinessException e) {
            throw new MessageDeliveryException(e.getErrorCode().getCode() + " " + e.getMessage());
        }
    }
}
