package com.telescope.canvas.canvas.service;

import com.telescope.canvas.canvas.dto.CanvasEventsMessage;
import com.telescope.canvas.canvas.dto.CursorMessage;
import com.telescope.canvas.canvas.dto.UserRef;
import com.telescope.canvas.canvas.dto.ViewportMessage;

import java.util.List;
import java.util.Map;

/**
 * 파드 사이에 중계하는 실시간 메시지 하나(#294, canvas.md 11.1). {@code kind}에 따라 쓰는 칸이 다르고 나머지는 비어 있다.
 *
 * @param origin   보낸 파드의 실행 ID. 받는 쪽은 자기 것이면 버린다(M1)
 * @param kind     {@link #EVENTS} / {@link #CURSOR} / {@link #VIEWPORT} / {@link #PRESENCE} / {@link #ACCESS} / {@link #SYNC} /
 *                 {@link #SYNC_REQUEST}
 * @param canvasId 캔버스 메시지의 캔버스. 파드 단위 메시지({@code presence-sync*})는 비어 있다
 * @param savedAt  {@link #EVENTS}: 저장이 커밋된 시각(epoch 밀리초). 전달 지연 지표에 쓴다(#295). 예전 파드가 보낸 메시지는 비어 있다
 * @param viewport {@link #VIEWPORT}: 보고 있는 영역(#636). 이 칸을 모르는 예전 파드는 종류를 몰라 버린다
 * @param presence {@link #SYNC}: 보낸 파드의 접속자 전체(캔버스 ID → 사람). 내려가는 파드는 빈 맵을 보낸다
 */
public record CanvasRelayMessage(
        String origin,
        String kind,
        Long canvasId,
        CanvasEventsMessage events,
        CursorMessage cursor,
        String presenceType,
        UserRef user,
        CanvasAccessChanged access,
        Map<Long, List<UserRef>> presence,
        Long savedAt,
        ViewportMessage viewport
) {

    /**
     * 중계 토픽({@code Topics.of("canvas", "realtime")}와 같은 값). 키는 캔버스 ID라 같은 캔버스의 메시지는 보낸 순서대로
     * 받는다(M2). {@code @KafkaListener}에 쓰려고 상수로 둔다.
     */
    public static final String TOPIC = "telescope.canvas.realtime";

    public static final String EVENTS = "events";
    public static final String CURSOR = "cursor";
    public static final String VIEWPORT = "viewport";
    public static final String PRESENCE = "presence";
    public static final String ACCESS = "access";
    public static final String SYNC = "presence-sync";
    public static final String SYNC_REQUEST = "presence-sync-request";

    /** 커밋된 이벤트 묶음. */
    public static CanvasRelayMessage events(String origin, Long canvasId, CanvasEventsMessage events, Long savedAt) {
        return new CanvasRelayMessage(origin, EVENTS, canvasId, events, null, null, null, null, null, savedAt, null);
    }

    /** 커서 위치. */
    public static CanvasRelayMessage cursor(String origin, Long canvasId, CursorMessage cursor) {
        return new CanvasRelayMessage(origin, CURSOR, canvasId, null, cursor, null, null, null, null, null, null);
    }

    /** 보고 있는 영역(#636). */
    public static CanvasRelayMessage viewport(String origin, Long canvasId, ViewportMessage viewport) {
        return new CanvasRelayMessage(origin, VIEWPORT, canvasId, null, null, null, null, null, null, null, viewport);
    }

    /** 이 파드에서 처음 들어옴({@code join})·완전히 나감({@code leave}). */
    public static CanvasRelayMessage presence(String origin, Long canvasId, String type, UserRef user) {
        return new CanvasRelayMessage(origin, PRESENCE, canvasId, null, null, type, user, null, null, null, null);
    }

    /** 공유 변경·캔버스 삭제. */
    public static CanvasRelayMessage access(String origin, CanvasAccessChanged access) {
        return new CanvasRelayMessage(origin, ACCESS, access.canvasId(), null, null, null, null, access, null, null, null);
    }

    /** 보낸 파드의 접속자 전체. */
    public static CanvasRelayMessage sync(String origin, Map<Long, List<UserRef>> presence) {
        return new CanvasRelayMessage(origin, SYNC, null, null, null, null, null, null, presence, null, null);
    }

    /** 새 파드가 다른 파드들에게 접속자 전체를 요청한다. */
    public static CanvasRelayMessage syncRequest(String origin) {
        return new CanvasRelayMessage(origin, SYNC_REQUEST, null, null, null, null, null, null, null, null, null);
    }

    /** 파티션 키. 캔버스 메시지는 캔버스 ID, 파드 단위 메시지는 보낸 파드의 실행 ID. */
    public String key() {
        return canvasId != null ? String.valueOf(canvasId) : origin;
    }
}
