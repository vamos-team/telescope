package com.telescope.common.auth;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.EnumSource;
import org.springframework.messaging.Message;
import org.springframework.messaging.MessageDeliveryException;
import org.springframework.messaging.simp.stomp.StompCommand;
import org.springframework.messaging.simp.stomp.StompHeaderAccessor;
import org.springframework.messaging.support.MessageBuilder;
import org.springframework.messaging.support.MessageHeaderAccessor;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/** STOMP 연결 인증. STOMP 1.2의 {@code STOMP} 명령도 {@code CONNECT}와 같게 다룬다. */
class StompAuthChannelInterceptorTest {

    /** 사용자 9는 강퇴된 회원(#516) */
    AccountStatusGuard guard = userId -> {
        if (userId == 9L) {
            throw new BusinessException(ErrorCode.ACCOUNT_REMOVED);
        }
    };

    StompAuthChannelInterceptor interceptor = new StompAuthChannelInterceptor(token -> switch (token) {
        case "good" -> 7L;
        case "removed" -> 9L;
        default -> throw new BusinessException(ErrorCode.UNAUTHENTICATED);
    }, guard);

    @ParameterizedTest
    @EnumSource(value = StompCommand.class, names = {"CONNECT", "STOMP"})
    void 연결_명령은_토큰을_검증해_사용자를_붙인다(StompCommand command) {
        Message<?> result = interceptor.preSend(connect(command, "Bearer good"), null);

        StompHeaderAccessor accessor = MessageHeaderAccessor.getAccessor(result, StompHeaderAccessor.class);
        assertThat(accessor.getUser()).isEqualTo(new UserPrincipal(7L));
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
        StompHeaderAccessor a = StompHeaderAccessor.create(command);
        a.setUser(new UserPrincipal(userId));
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
