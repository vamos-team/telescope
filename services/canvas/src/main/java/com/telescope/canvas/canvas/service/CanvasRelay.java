package com.telescope.canvas.canvas.service;

/**
 * 실시간 메시지를 다른 canvas 파드로 중계한다(#294, canvas.md 11.1). Kafka 주소가 없으면 구현이 없고,
 * 알림기는 중계 없이 자기 파드에만 보낸다(M6).
 */
public interface CanvasRelay {

    /** 다른 파드로 보낸다. 기다리지 않으며, 실패해도 예외를 던지지 않는다(M4). */
    void publish(CanvasRelayMessage message);
}
