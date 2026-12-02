package com.telescope.canvas.canvas.service;

import com.telescope.common.event.EventPublisher;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/** 중계 발행이 부르는 쪽을 막지 않고, 순서를 지키고, 넘치면 버리는지(#294, canvas.md 11.1 M8). */
class KafkaCanvasRelayTest {

    EventPublisher publisher = mock(EventPublisher.class);
    KafkaCanvasRelay relay = new KafkaCanvasRelay(publisher);
    CountDownLatch release = new CountDownLatch(1);

    @AfterEach
    void tearDown() throws InterruptedException {
        release.countDown();
        relay.shutdown();
    }

    private static CanvasRelayMessage cursor(long canvasId) {
        return CanvasRelayMessage.cursor("me", canvasId, null);
    }

    @Test
    void Kafka가_막혀도_부르는_쪽은_바로_돌아온다() {
        when(publisher.publish(anyString(), anyString(), anyString(), anyInt(), any())).thenAnswer(inv -> {
            release.await(); // 메타데이터를 못 받아 send()가 막힌 상황
            return CompletableFuture.completedFuture(null);
        });

        long started = System.nanoTime();
        relay.publish(cursor(1));
        relay.publish(cursor(1));

        assertThat(TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - started)).isLessThan(500);
    }

    @Test
    void 보낸_순서대로_발행한다() throws InterruptedException {
        List<String> keys = new CopyOnWriteArrayList<>();
        CountDownLatch done = new CountDownLatch(50);
        when(publisher.publish(anyString(), anyString(), anyString(), anyInt(), any())).thenAnswer(inv -> {
            keys.add(inv.getArgument(1));
            done.countDown();
            return CompletableFuture.completedFuture(null);
        });

        for (int i = 0; i < 50; i++) {
            relay.publish(cursor(i));
        }

        assertThat(done.await(5, TimeUnit.SECONDS)).isTrue();
        assertThat(keys).containsExactlyElementsOf(java.util.stream.IntStream.range(0, 50).mapToObj(String::valueOf).toList());
    }

    @Test
    void 대기열이_차면_새_메시지를_버린다() {
        when(publisher.publish(anyString(), anyString(), anyString(), anyInt(), any())).thenAnswer(inv -> {
            release.await();
            return CompletableFuture.completedFuture(null);
        });

        for (int i = 0; i < KafkaCanvasRelay.QUEUE_CAPACITY + 10; i++) {
            relay.publish(cursor(1));
        }

        // 하나는 발행 스레드가 잡고 있고, 대기열 크기만큼 쌓인 뒤 나머지는 버린다
        assertThat(relay.droppedCount()).isBetween(9L, 10L);
    }

    @Test
    void 발행이_예외를_던져도_다음_메시지를_보낸다() throws InterruptedException {
        CountDownLatch second = new CountDownLatch(1);
        when(publisher.publish(anyString(), anyString(), anyString(), anyInt(), any()))
                .thenThrow(new IllegalStateException("broker down"))
                .thenAnswer(inv -> {
                    second.countDown();
                    return CompletableFuture.completedFuture(null);
                });

        relay.publish(cursor(1));
        relay.publish(cursor(2));

        assertThat(second.await(5, TimeUnit.SECONDS)).isTrue();
    }
}
