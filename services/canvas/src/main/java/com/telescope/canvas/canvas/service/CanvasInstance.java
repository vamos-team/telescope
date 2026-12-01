package com.telescope.canvas.canvas.service;

import org.springframework.stereotype.Component;

import java.util.UUID;

/**
 * 이 canvas 실행(파드)의 ID. 뜰 때마다 새로 만든다. 파드 간 중계에서 자기가 보낸 메시지를 거르고(canvas.md 11.1 M1),
 * 컨슈머 그룹을 파드마다 다르게 두는 데(M3) 쓴다.
 */
@Component
public class CanvasInstance {

    private final String id = UUID.randomUUID().toString();

    /** 이 실행의 ID. */
    public String id() {
        return id;
    }
}
