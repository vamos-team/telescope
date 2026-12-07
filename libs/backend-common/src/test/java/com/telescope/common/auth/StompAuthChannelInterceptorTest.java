package com.telescope.common.auth;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.EnumSource;
import org.springframework.messaging.Message;
import org.springframework.messaging.MessageDeliveryException;
import org.springframework.messaging.simp.stomp.StompCommand;
import org.springframework.messaging.simp.stomp.StompHeaderAccessor;
import org.springframework.messaging.support.MessageBuilder;
import org.springframework.messaging.support.MessageHeaderAccessor;

import java.time.Instant;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/** STOMP 연결 인증. STOMP 1.2의 {@code STOMP} 명령도 {@code CONNECT}와 같게 다룬다. */
class StompAuthChannelInterceptorTest {

    static final Instant ISSUED = Instant.parse("2026-12-07T01:00:00Z");
    /** 사용자 7이 강퇴되기 전에 받은 토큰의 발급 시각 */
    static final Instant BEFORE_REMOVAL = Instant.parse("2026-12-07T00:00:00Z");

    /** 사용자 9는 강퇴된 회원, 사용자 7은 다시 승인됐지만 {@link #BEFORE_REMOVAL}에 받은 토큰은 막힌다(#516) */
    AccountStatusGuard guard = (userId, issuedAt) -> {
        if (userId == 9L) {
            throw new BusinessException(ErrorCode.ACCOUNT_REMOVED);
        }
        if (BEFORE_REMOVAL.equals(issuedAt)) {
            throw new BusinessException(ErrorCode.UNAUTHENTICATED);
        }
    };

    AccessTokenVerifier verifier = new AccessTokenVerifier() {
        @Override
        public Long verify(String token) {
            return authenticate(token).id();
        }

        @Override
        public AuthenticatedUser authenticate(String token) {
            return switch (token) {
                case "good" -> new AuthenticatedUser(7L, "USER", ISSUED);
                case "old" -> new AuthenticatedUser(7L, "USER", BEFORE_REMOVAL);
                case "removed" -> new AuthenticatedUser(9L, "USER", ISSUED);
                default -> throw new BusinessException(ErrorCode.UNAUTHENTICATED);
            };
        }
    };

    StompAuthChannelInterceptor interceptor = new StompAuthChannelInterceptor(verifier, guard);

    @ParameterizedTest
    @EnumSource(value = StompCommand.class, names = {"CONNECT", "STOMP"})
    void 연결_명령은_토큰을_검증해_사용자를_붙인다(StompCommand command) {
        Message<?> result = interceptor.preSend(connect(command, "Bearer good"), null);

        StompHeaderAccessor accessor = MessageHeaderAccessor.getAccessor(result, StompHeaderAccessor.class);
        assertThat(accessor.getUser()).isEqualTo(new UserPrincipal(7L, ISSUED));
    }

    @ParameterizedTest
    @EnumSource(value = StompCommand.class, names = {"CONNECT", "STOMP"})
    void 연결_명령의_토큰이_없거나_틀리면_거절한다(StompCommand command) {
        assertThatThrownBy(() -> interceptor.preSend(connect(command, null), null))
                .isInstanceOf(MessageDeliveryException.class).hasMessageContaining("A002");
        assertThatThrownBy(() -> interceptor.preSend(connect(command, "Bearer bad"), null))
                .isInstanceOf(MessageDeliveryException.class).hasMessageContaining("A002");
    }

    @ParameterizedTest
    @EnumSource(value = StompCommand.class, names = {"CONNECT", "STOMP"})
    void 강퇴된_회원은_토큰이_유효해도_연결을_거절한다(StompCommand command) {
        assertThatThrownBy(() -> interceptor.preSend(connect(command, "Bearer removed"), null))
                .isInstanceOf(MessageDeliveryException.class).hasMessageContaining("A009");
    }

    /** 다시 승인된 회원이라도 강퇴 전에 받은 토큰으로는 연결 · 구독 · 보내기를 할 수 없다 */
    @Test
    void 강퇴_전에_받은_토큰은_연결과_연결_뒤_프레임을_A002로_거절한다() {
        assertThatThrownBy(() -> interceptor.preSend(connect(StompCommand.CONNECT, "Bearer old"), null))
                .isInstanceOf(MessageDeliveryException.class).hasMessageContaining("A002");
        for (StompCommand command : new StompCommand[] {StompCommand.SUBSCRIBE, StompCommand.SEND}) {
            Message<byte[]> frame = frame(command, new UserPrincipal(7L, BEFORE_REMOVAL));
            assertThatThrownBy(() -> interceptor.preSend(frame, null))
                    .isInstanceOf(MessageDeliveryException.class).hasMessageContaining("A002");
        }
    }

    /** 연결한 뒤 강퇴되면 구독 · 보내기를 막는다. 연결 끊기는 그대로 통과한다 */
    @ParameterizedTest
    @EnumSource(value = StompCommand.class, names = {"SUBSCRIBE", "SEND", "DISCONNECT"})
    void 연결_뒤_강퇴된_회원의_프레임은_끊기만_통과한다(StompCommand command) {
        Message<byte[]> frame = frame(command, 9L);

        if (command == StompCommand.DISCONNECT) {
            assertThat(interceptor.preSend(frame, null)).isSameAs(frame);
        } else {
            assertThatThrownBy(() -> interceptor.preSend(frame, null))
                    .isInstanceOf(MessageDeliveryException.class).hasMessageContaining("A009");
        }
        Message<byte[]> ok = frame(command, 7L);
        assertThat(interceptor.preSend(ok, null)).isSameAs(ok);
    }

    private static Message<byte[]> frame(StompCommand command, Long userId) {
        return frame(command, new UserPrincipal(userId, ISSUED));
    }

    private static Message<byte[]> frame(StompCommand command, UserPrincipal user) {
        StompHeaderAccessor a = StompHeaderAccessor.create(command);
        a.setUser(user);
        a.setLeaveMutable(true);
        return MessageBuilder.createMessage(new byte[0], a.getMessageHeaders());
    }

    private static Message<byte[]> connect(StompCommand command, String authorization) {
        StompHeaderAccessor a = StompHeaderAccessor.create(command);
        if (authorization != null) {
            a.addNativeHeader("Authorization", authorization);
        }
        a.setLeaveMutable(true);
        return MessageBuilder.createMessage(new byte[0], a.getMessageHeaders());
    }
}
