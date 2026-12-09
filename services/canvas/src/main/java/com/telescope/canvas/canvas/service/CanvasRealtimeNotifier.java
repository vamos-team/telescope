package com.telescope.canvas.canvas.service;

import com.telescope.canvas.canvas.dto.CanvasEventsMessage;
import com.telescope.canvas.canvas.dto.CanvasUserNotice;
import com.telescope.canvas.canvas.dto.CursorMessage;
import com.telescope.canvas.canvas.dto.PresenceMessage;
import com.telescope.canvas.canvas.dto.UserRef;
import com.telescope.canvas.canvas.dto.ViewportMessage;
import com.telescope.canvas.canvas.entity.CanvasRole;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.messaging.simp.SimpMessagingTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.event.TransactionPhase;
import org.springframework.transaction.event.TransactionalEventListener;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * 캔버스 실시간 메시지를 보낸다. 규약은 {@code docs/backend/api-spec.md} 5.5·5.6.
 *
 * <p>이벤트·권한 변경은 트랜잭션이 커밋된 뒤에만 보낸다({@code AFTER_COMMIT}). 롤백된 묶음(글 충돌 등)은 보내지 않는다.
 * 보내는 쪽 필터({@link CanvasRealtimeRegistry})가 권한 확인을 통과한 구독에만 캔버스 메시지를 전달한다.
 *
 * <p>파드가 여럿이면(#294, canvas.md 11.1) 자기 파드 구독자에게 먼저 보내고 같은 내용을 다른 파드로 중계한다(M1).
 * 다른 파드에서 온 메시지는 {@link #onRemote}가 받아 자기 파드 구독자에게 보낸다. 중계가 꺼져 있으면(M6) 다른 파드 접속자는
 * 늘 비어 있어 예전과 같게 동작한다.
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class CanvasRealtimeNotifier {

    static final String JOIN = "join";
    static final String LEAVE = "leave";

    private final SimpMessagingTemplate messaging;
    private final CanvasRealtimeRegistry registry;
    private final RemotePresence remote;
    private final CanvasInstance instance;
    private final ObjectProvider<CanvasRelay> relay;
    private final CanvasAccessService access;
    /**
     * 접속자 들어옴·나감 판단(이전 상태 읽기 → 바꾸기 → 알릴지 정하기)을 한 줄로 세운다. 다른 파드 메시지·만료·이 파드의 변화가
     * 겹쳐 판단이 어긋나지 않게 한다(PR #296 리뷰).
     */
    private final Object presenceLock = new Object();

    /** 커밋된 이벤트 묶음을 그 캔버스 구독자에게 보내고 다른 파드로 중계한다. */
    @TransactionalEventListener(phase = TransactionPhase.AFTER_COMMIT)
    public void onEventsCommitted(CanvasEventsCommitted committed) {
        long savedAt = System.currentTimeMillis();
        CanvasEventsMessage message = new CanvasEventsMessage(committed.firstSeq(), committed.lastSeq(),
                committed.requestId(), committed.author(), committed.events(), committed.textVersions(), committed.source());
        sendEvents(committed.canvasId(), message, CanvasDeliveryTimer.headers(savedAt, CanvasDeliveryTimer.LOCAL));
        relay(CanvasRelayMessage.events(instance.id(), committed.canvasId(), message, savedAt));
    }

    /**
     * 공유 변경·캔버스 삭제가 커밋되면, 이 파드에서 권한이 사라진 사람의 구독을 끊고 알린 뒤 다른 파드로 중계한다.
     * 다른 파드도 자기 파드의 구독을 같은 방식으로 끊는다.
     */
    @TransactionalEventListener(phase = TransactionPhase.AFTER_COMMIT)
    public void onAccessChanged(CanvasAccessChanged changed) {
        applyAccess(changed);
        relay(CanvasRelayMessage.access(instance.id(), changed));
    }

    /** 다른 사람에게 커서 위치를 보낸다(저장하지 않음). 사람 정보는 구독할 때 읽어 둔 값이다. */
    public void cursor(Long canvasId, UserRef user, double x, double y) {
        CursorMessage message = new CursorMessage(user, x, y);
        sendCursor(canvasId, message);
        relay(CanvasRelayMessage.cursor(instance.id(), canvasId, message));
    }

    /** 다른 사람에게 보고 있는 영역을 보낸다(저장하지 않음, #636). 커서와 같이 다른 파드로도 중계한다. */
    public void viewport(Long canvasId, ViewportMessage message) {
        sendViewport(canvasId, message);
        relay(CanvasRelayMessage.viewport(instance.id(), canvasId, message));
    }

    /**
     * 이 파드에서 처음 들어옴({@code join})·완전히 나감({@code leave})을 알린다. 그 사람이 다른 파드에도 있으면
     * 모든 파드를 통틀어서는 바뀐 게 없으므로 이 파드 구독자에게 보내지 않는다(M5). 다른 파드에는 늘 중계한다.
     */
    public void presence(Long canvasId, String type, UserRef user) {
        synchronized (presenceLock) {
            if (!remote.isPresent(canvasId, user.id())) {
                sendPresence(canvasId, type, user);
            }
        }
        relay(CanvasRelayMessage.presence(instance.id(), canvasId, type, user));
    }

    /** 이 캔버스의 지금 접속자. 이 파드와 다른 파드를 합치고 한 사람은 한 번만(D22, M5). */
    public List<UserRef> presentUsers(Long canvasId) {
        Map<Long, UserRef> users = new LinkedHashMap<>();
        registry.presentUsers(canvasId).forEach(u -> users.putIfAbsent(u.id(), u));
        remote.users(canvasId).forEach(u -> users.putIfAbsent(u.id(), u));
        return List.copyOf(users.values());
    }

    /** 다른 파드에서 온 중계 메시지를 이 파드 구독자에게 보낸다. 칸이 빠진 메시지는 버린다. */
    public void onRemote(CanvasRelayMessage message) {
        long now = System.nanoTime();
        switch (message.kind()) {
            case CanvasRelayMessage.EVENTS -> {
                if (message.canvasId() != null && message.events() != null) {
                    // 권한 회수 중계를 놓쳤어도 회수된 사람에게 변경 내용이 가지 않게, 보내기 전에 이 캔버스 구독자의 권한을 확인한다(M7)
                    recheckAccess(message.canvasId());
                    sendEvents(message.canvasId(), message.events(),
                            CanvasDeliveryTimer.headers(message.savedAt(), CanvasDeliveryTimer.RELAY));
                }
            }
            case CanvasRelayMessage.CURSOR -> {
                if (message.canvasId() != null && message.cursor() != null) {
                    sendCursor(message.canvasId(), message.cursor());
                }
            }
            case CanvasRelayMessage.VIEWPORT -> {
                if (message.canvasId() != null && message.viewport() != null) {
                    sendViewport(message.canvasId(), message.viewport());
                }
            }
            case CanvasRelayMessage.PRESENCE -> remotePresence(message, now);
            case CanvasRelayMessage.ACCESS -> {
                if (message.access() != null) {
                    applyAccess(message.access());
                }
            }
            case CanvasRelayMessage.SYNC -> remoteSync(message.origin(), message.presence(), now);
            case CanvasRelayMessage.SYNC_REQUEST -> publishSync();
            case null, default -> log.debug("모르는 canvas 중계 메시지: kind={}", message.kind());
        }
    }

    /** 이 파드의 접속자 전체를 다른 파드로 보낸다(10초마다, 요청을 받을 때). */
    public void publishSync() {
        relay(CanvasRelayMessage.sync(instance.id(), registry.presenceByCanvas()));
    }

    /** 이 파드가 내려간다. 다른 파드가 이 파드의 접속자를 바로 지우게 빈 목록을 보낸다. */
    public void publishLeaving() {
        relay(CanvasRelayMessage.sync(instance.id(), Map.of()));
    }

    /** 다른 파드들에게 접속자 전체를 요청한다(이 파드가 막 떴을 때). */
    public void requestSync() {
        relay(CanvasRelayMessage.syncRequest(instance.id()));
    }

    /** 소식이 끊긴 파드의 접속자를 지우고, 그 때문에 완전히 나간 사람을 이 파드 구독자에게 알린다. */
    public void expireRemote(long nowNanos) {
        synchronized (presenceLock) {
            // 같은 사람이 함께 만료된 두 파드에 있었으면 한 번만 알린다(PR #296 리뷰)
            Map<String, RemotePresence.Entry> expired = new LinkedHashMap<>();
            remote.expire(nowNanos).forEach(e -> expired.putIfAbsent(e.canvasId() + ":" + e.user().id(), e));
            for (RemotePresence.Entry e : expired.values()) {
                if (!presentAnywhere(e.canvasId(), e.user().id())) {
                    sendPresence(e.canvasId(), LEAVE, e.user());
                }
            }
        }
    }

    /**
     * 이 파드 구독자의 캔버스 권한을 DB에서 다시 확인하고, 잃은 사람은 공유 변경과 같은 방식으로 구독을 끊고 알린다(M7).
     * 권한 회수 중계를 놓쳐도 이 주기 안에 끝나게 한다. 다른 파드에는 중계하지 않는다(각 파드가 자기 구독을 확인한다).
     */
    public void recheckAccess() {
        registry.subscribersByCanvas().forEach(this::recheckAccess);
    }

    /** 이 캔버스의 이 파드 구독자 권한을 다시 확인한다. 구독자가 없으면 DB를 읽지 않는다. */
    private void recheckAccess(Long canvasId) {
        Set<Long> userIds = registry.subscribersOf(canvasId);
        if (!userIds.isEmpty()) {
            recheckAccess(canvasId, userIds);
        }
    }

    private void recheckAccess(Long canvasId, Set<Long> userIds) {
        CanvasAccessService.AccessLoss loss = access.lostAccess(canvasId, userIds);
        if (!loss.userIds().isEmpty()) {
            log.info("권한을 잃은 구독을 끊는다: canvasId={}, users={}, deleted={}", canvasId, loss.userIds().size(), loss.deleted());
            applyAccess(new CanvasAccessChanged(canvasId, loss.userIds(), Map.of(), loss.deleted()));
        }
    }

    private void applyAccess(CanvasAccessChanged changed) {
        List<CanvasRealtimeRegistry.Subscription> left = registry.revoke(changed.canvasId(), changed.revokedUserIds());
        String type = changed.deleted() ? "deleted" : "revoked";
        for (Long userId : changed.revokedUserIds()) {
            notifyUser(userId, new CanvasUserNotice(type, changed.canvasId(), null));
        }
        for (Map.Entry<Long, CanvasRole> e : changed.changedRoles().entrySet()) {
            notifyUser(e.getKey(), new CanvasUserNotice("role_changed", changed.canvasId(), e.getValue()));
        }
        left.forEach(s -> presence(s.canvasId(), LEAVE, s.user()));
    }

    /** 다른 파드의 들어옴·나감. 모든 파드를 통틀어 처음 들어오거나 완전히 나갈 때만 이 파드 구독자에게 보낸다(M5). */
    private void remotePresence(CanvasRelayMessage message, long now) {
        Long canvasId = message.canvasId();
        UserRef user = message.user();
        if (canvasId == null || user == null || user.id() == null) {
            return;
        }
        synchronized (presenceLock) {
            boolean before = presentAnywhere(canvasId, user.id());
            if (JOIN.equals(message.presenceType())) {
                remote.join(message.origin(), canvasId, user, now);
            } else if (LEAVE.equals(message.presenceType())) {
                remote.leave(message.origin(), canvasId, user.id(), now);
            } else {
                return;
            }
            deliverChange(canvasId, user, before, presentAnywhere(canvasId, user.id()));
        }
    }

    /** 다른 파드의 접속자 전체. 그 파드 때문에 생기거나 사라진 사람만 이 파드 구독자에게 알린다. */
    private void remoteSync(String pod, Map<Long, List<UserRef>> snapshot, long now) {
        if (pod == null) {
            return;
        }
        Map<String, RemotePresence.Entry> snapshotEntries = new LinkedHashMap<>();
        if (snapshot != null) {
            snapshot.forEach((canvasId, users) -> {
                if (canvasId != null && users != null) {
                    users.stream().filter(u -> u != null && u.id() != null)
                            .forEach(u -> snapshotEntries.putIfAbsent(canvasId + ":" + u.id(), new RemotePresence.Entry(canvasId, u)));
                }
            });
        }
        synchronized (presenceLock) {
            Map<String, RemotePresence.Entry> affected = new LinkedHashMap<>();
            remote.entriesOf(pod).forEach(e -> affected.putIfAbsent(e.canvasId() + ":" + e.user().id(), e));
            snapshotEntries.forEach((k, e) -> affected.putIfAbsent(k, e));
            Map<String, Boolean> before = new LinkedHashMap<>();
            affected.forEach((k, e) -> before.put(k, presentAnywhere(e.canvasId(), e.user().id())));
            remote.replace(pod, snapshot, now);
            affected.forEach((k, e) -> deliverChange(e.canvasId(), e.user(), before.get(k),
                    presentAnywhere(e.canvasId(), e.user().id())));
        }
    }

    private void deliverChange(Long canvasId, UserRef user, boolean before, boolean after) {
        if (!before && after) {
            sendPresence(canvasId, JOIN, user);
        } else if (before && !after) {
            sendPresence(canvasId, LEAVE, user);
        }
    }

    private boolean presentAnywhere(Long canvasId, Long userId) {
        return registry.isPresent(canvasId, userId) || remote.isPresent(canvasId, userId);
    }

    private void sendEvents(Long canvasId, CanvasEventsMessage message, Map<String, Object> headers) {
        messaging.convertAndSend(CanvasDestination.topicOf(canvasId, CanvasDestination.EVENTS), message, headers);
    }

    private void sendCursor(Long canvasId, CursorMessage message) {
        messaging.convertAndSend(CanvasDestination.topicOf(canvasId, CanvasDestination.CURSORS), message);
    }

    private void sendViewport(Long canvasId, ViewportMessage message) {
        messaging.convertAndSend(CanvasDestination.topicOf(canvasId, CanvasDestination.VIEWPORTS), message);
    }

    private void sendPresence(Long canvasId, String type, UserRef user) {
        messaging.convertAndSend(CanvasDestination.topicOf(canvasId, CanvasDestination.PRESENCE),
                new PresenceMessage(type, user));
    }

    private void notifyUser(Long userId, CanvasUserNotice notice) {
        messaging.convertAndSendToUser(String.valueOf(userId), "/queue/canvases", notice);
    }

    private void relay(CanvasRelayMessage message) {
        relay.ifAvailable(r -> r.publish(message));
    }
}
