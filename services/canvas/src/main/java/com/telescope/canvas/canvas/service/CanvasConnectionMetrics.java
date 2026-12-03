package com.telescope.canvas.canvas.service;

import io.micrometer.core.instrument.FunctionCounter;
import io.micrometer.core.instrument.Gauge;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.binder.MeterBinder;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;
import org.springframework.web.socket.config.WebSocketMessageBrokerStats;

/** 이 파드의 WebSocket 연결 지표(#295, canvas.md 15장). 값은 Spring이 세는 것을 그대로 쓴다. */
@Component
@RequiredArgsConstructor
public class CanvasConnectionMetrics implements MeterBinder {

    private final WebSocketMessageBrokerStats stats;

    /** 지금 연결 수와, 느려서 서버가 끊은 연결 수를 등록한다. */
    @Override
    public void bindTo(MeterRegistry registry) {
        Gauge.builder("canvas.ws.sessions", stats, s -> s.getWebSocketSessionStats().getWebSocketSessions())
                .description("이 파드에 연결된 WebSocket 세션 수").register(registry);
        FunctionCounter.builder("canvas.ws.slow.closed", stats, s -> s.getWebSocketSessionStats().getLimitExceededSessions())
                .description("보내기가 밀려(시간·버퍼 한도 초과) 서버가 끊은 세션 수").register(registry);
    }
}
