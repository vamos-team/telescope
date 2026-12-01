package com.telescope.canvas.canvas.service;

import com.telescope.common.event.ConditionalOnKafka;
import com.telescope.common.event.EventPublisher;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;

/** Kafka로 다른 파드에 중계한다. 주소가 있을 때만 켜진다(M6). */
@Slf4j
@Component
@ConditionalOnKafka
@RequiredArgsConstructor
public class KafkaCanvasRelay implements CanvasRelay {

    static final int EVENT_VERSION = 1;

    private final EventPublisher publisher;

    /**
     * 봉투에 담아 보낸다. 보내기 실패는 경고만 남긴다. 같은 파드 전달은 이미 끝났고, 다른 파드의 변경 누락은
     * 화면이 이벤트 번호로 알아채 다시 조회한다(M4).
     */
    @Override
    public void publish(CanvasRelayMessage message) {
        try {
            publisher.publish(CanvasRelayMessage.TOPIC, message.key(), message.kind(), EVENT_VERSION, message)
                    .whenComplete((result, error) -> {
                        if (error != null) {
                            log.warn("canvas 중계 발행 실패: kind={}, canvasId={}, reason={}",
                                    message.kind(), message.canvasId(), error.getClass().getSimpleName());
                        }
                    });
        } catch (RuntimeException e) {
            log.warn("canvas 중계 발행 실패: kind={}, canvasId={}, reason={}",
                    message.kind(), message.canvasId(), e.getClass().getSimpleName());
        }
    }
}
