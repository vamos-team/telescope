package com.telescope.canvas.canvas.service;

import io.micrometer.core.instrument.FunctionCounter;
import io.micrometer.core.instrument.Gauge;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.binder.MeterBinder;
import com.telescope.common.event.ConditionalOnKafka;
import com.telescope.common.event.EventPublisher;
import io.opentelemetry.context.Context;
import jakarta.annotation.PreDestroy;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;

import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;

/**
 * Kafka로 다른 파드에 중계한다. 주소가 있을 때만 켜진다(M6).
 *
 * <p>발행은 전용 스레드 하나가 맡는다(canvas.md 11.1 M8). Kafka 메타데이터를 받지 못하면 프로듀서의 {@code send()}가
 * {@code max.block.ms}까지 막히는데, 부르는 쪽(편집 저장 요청 스레드, STOMP 수신 스레드)이 그동안 멈추면 안 되기 때문이다.
 * 스레드가 하나라 보낸 순서가 유지된다(같은 캔버스 메시지 순서, M2). 대기열이 차면 새 메시지를 버리고 경고를 남긴다(최선 전달, M4).
 */
@Slf4j
@Component
@ConditionalOnKafka
public class KafkaCanvasRelay implements CanvasRelay, MeterBinder {

    static final int EVENT_VERSION = 1;
    /** 대기열 크기. 커서가 몰려도 몇 초 분량을 담는다. 넘치면 버린다. */
    static final int QUEUE_CAPACITY = 10_000;
    private static final long DROP_LOG_EVERY = 1_000;

    private final EventPublisher publisher;
    private final ThreadPoolExecutor executor;
    private final AtomicLong dropped = new AtomicLong();

    public KafkaCanvasRelay(EventPublisher publisher) {
        this.publisher = publisher;
        this.executor = new ThreadPoolExecutor(1, 1, 0, TimeUnit.MILLISECONDS, new LinkedBlockingQueue<>(QUEUE_CAPACITY),
                r -> {
                    Thread t = new Thread(r, "canvas-relay");
                    t.setDaemon(true);
                    return t;
                },
                (r, e) -> {
                    long n = dropped.incrementAndGet();
                    if (n == 1 || n % DROP_LOG_EVERY == 0) {
                        log.warn("canvas 중계 대기열이 차서 메시지를 버렸다: 누적 {}건", n);
                    }
                });
    }

    /** 대기열에 넣고 바로 돌아온다. 실제 발행은 전용 스레드가 순서대로 한다. 실패는 경고만 남긴다(M4). */
    @Override
    public void publish(CanvasRelayMessage message) {
        try {
            executor.execute(Context.current().wrap(() -> send(message)));
        } catch (RejectedExecutionException e) {
            // 종료 중이면 버린다(다른 파드는 만료로 정리한다)
        }
    }

    private void send(CanvasRelayMessage message) {
        try {
            publisher.publish(CanvasRelayMessage.TOPIC, message.key(), message.kind(), EVENT_VERSION, message)
                    .whenComplete((result, error) -> {
                        if (error != null) {
                            warn(message, error);
                        }
                    });
        } catch (RuntimeException e) {
            warn(message, e);
        }
    }

    /** 내려갈 때 남은 메시지(특히 "이 파드 접속자 비움")를 잠깐 기다려 보낸다. */
    @PreDestroy
    public void shutdown() throws InterruptedException {
        executor.shutdown();
        if (!executor.awaitTermination(3, TimeUnit.SECONDS)) {
            executor.shutdownNow();
        }
    }

    /** 다른 파드로 보낼 대기열 길이와 버린 건수를 지표로 내보낸다(#295). */
    @Override
    public void bindTo(MeterRegistry registry) {
        Gauge.builder("canvas.relay.queued", executor, e -> e.getQueue().size())
                .description("다른 파드로 보내려고 기다리는 메시지 수").register(registry);
        FunctionCounter.builder("canvas.relay.dropped", dropped, AtomicLong::get)
                .description("대기열이 차서 다른 파드로 보내지 못하고 버린 메시지 수").register(registry);
    }

    /** 대기열이 차서 버린 누적 건수. */
    long droppedCount() {
        return dropped.get();
    }

    private static void warn(CanvasRelayMessage message, Throwable error) {
        log.warn("canvas 중계 발행 실패: kind={}, canvasId={}, reason={}",
                message.kind(), message.canvasId(), error.getClass().getSimpleName());
    }
}
