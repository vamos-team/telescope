package com.telescope.canvas.canvas.service;

import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import org.springframework.messaging.Message;
import org.springframework.messaging.MessageChannel;
import org.springframework.messaging.MessageHandler;
import org.springframework.messaging.simp.SimpMessageHeaderAccessor;
import org.springframework.messaging.support.ExecutorChannelInterceptor;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.util.Map;

/**
 * 캔버스 변경의 전달 지연({@code canvas.events.delivery})을 잰다(#295, canvas.md 15장): 저장이 커밋된 때부터 구독자 연결에 쓸 때까지.
 * 구독자마다 한 번씩 센다.
 *
 * <p>시각은 메시지의 내부 헤더로 나른다. STOMP로는 나가지 않아 화면이 받는 내용은 그대로다.
 * 다른 파드를 거친 변경({@link #RELAY})은 두 파드의 시계 차이만큼 오차가 있다.
 */
@Component
public class CanvasDeliveryTimer implements ExecutorChannelInterceptor {

    /** 이 파드에서 저장한 변경. */
    static final String LOCAL = "local";
    /** 다른 파드에서 저장해 Kafka로 온 변경. */
    static final String RELAY = "relay";

    private static final String SAVED_AT = "canvasSavedAt";
    private static final String SOURCE = "canvasSource";

    private final Map<String, Timer> timers;

    public CanvasDeliveryTimer(MeterRegistry registry) {
        this.timers = Map.of(LOCAL, timer(registry, LOCAL), RELAY, timer(registry, RELAY));
    }

    /** 변경을 보낼 때 붙일 헤더. 저장 시각을 모르면(예전 파드가 보낸 메시지) 재지 않는다. */
    static Map<String, Object> headers(Long savedAt, String source) {
        SimpMessageHeaderAccessor accessor = SimpMessageHeaderAccessor.create();
        if (savedAt != null) {
            accessor.setHeader(SAVED_AT, savedAt);
            accessor.setHeader(SOURCE, source);
        }
        accessor.setLeaveMutable(true);
        return accessor.getMessageHeaders();
    }

    /** 구독자 연결에 쓴 뒤 걸린 시간을 남긴다. 쓰지 못한 메시지는 세지 않는다. */
    @Override
    public void afterMessageHandled(Message<?> message, MessageChannel channel, MessageHandler handler, Exception ex) {
        if (ex == null && message.getHeaders().get(SAVED_AT) instanceof Long savedAt
                && message.getHeaders().get(SOURCE) instanceof String source) {
            timers.get(source).record(Duration.ofMillis(Math.max(0, System.currentTimeMillis() - savedAt)));
        }
    }

    private static Timer timer(MeterRegistry registry, String source) {
        return Timer.builder("canvas.events.delivery")
                .description("변경 저장부터 구독자 연결에 쓸 때까지 걸린 시간")
                .tag("source", source)
                .publishPercentileHistogram()
                .minimumExpectedValue(Duration.ofMillis(1))
                .maximumExpectedValue(Duration.ofSeconds(10))
                .register(registry);
    }
}
