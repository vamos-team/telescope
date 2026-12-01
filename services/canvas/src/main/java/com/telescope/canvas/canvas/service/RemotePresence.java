package com.telescope.canvas.canvas.service;

import com.telescope.canvas.canvas.dto.UserRef;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 다른 canvas 파드의 접속자를 파드별로 기억한다(#294, canvas.md 11.1 M5). 자기 파드의 접속자는
 * {@link CanvasRealtimeRegistry}에 있다. Kafka 중계가 꺼져 있으면 늘 비어 있다.
 *
 * <p>들어옴·나감 중계와 파드의 전체 목록(10초마다)으로 채우고, {@link #TTL_NANOS} 동안 소식이 없는 파드는 지운다.
 */
@Component
public class RemotePresence {

    /** 이 시간 동안 소식(전체 목록·들어옴·나감)이 없는 파드는 내려간 것으로 본다. 전체 목록 주기(10초)의 3배 남짓. */
    public static final long TTL_NANOS = 35_000_000_000L;

    /** 다른 파드의 접속자 한 명. */
    public record Entry(Long canvasId, UserRef user) {
    }

    private static final class Pod {
        private final Map<Long, Map<Long, UserRef>> canvases = new HashMap<>();
        private long lastSeenNanos;
    }

    private final Map<String, Pod> pods = new HashMap<>();

    /** 다른 파드 어디든 이 사람이 이 캔버스에 있는지. */
    public synchronized boolean isPresent(Long canvasId, Long userId) {
        return pods.values().stream().anyMatch(p -> p.canvases.getOrDefault(canvasId, Map.of()).containsKey(userId));
    }

    /** 다른 파드들의 이 캔버스 접속자. 한 사람은 한 번만. */
    public synchronized List<UserRef> users(Long canvasId) {
        Map<Long, UserRef> users = new LinkedHashMap<>();
        pods.values().forEach(p -> p.canvases.getOrDefault(canvasId, Map.of()).forEach(users::putIfAbsent));
        return List.copyOf(users.values());
    }

    /** 다른 파드에서 처음 들어왔다. */
    public synchronized void join(String pod, Long canvasId, UserRef user, long nowNanos) {
        Pod p = touch(pod, nowNanos);
        p.canvases.computeIfAbsent(canvasId, k -> new HashMap<>()).put(user.id(), user);
    }

    /** 다른 파드에서 완전히 나갔다. */
    public synchronized void leave(String pod, Long canvasId, Long userId, long nowNanos) {
        Pod p = touch(pod, nowNanos);
        Map<Long, UserRef> users = p.canvases.get(canvasId);
        if (users != null) {
            users.remove(userId);
            if (users.isEmpty()) {
                p.canvases.remove(canvasId);
            }
        }
    }

    /** 이 파드에 대해 지금 기억하는 접속자. */
    public synchronized List<Entry> entriesOf(String pod) {
        Pod p = pods.get(pod);
        return p == null ? List.of() : entries(p);
    }

    /**
     * 파드의 접속자 전체를 받은 것으로 바꾼다. 빈 목록이면(파드가 내려감) 그 파드를 지운다.
     *
     * @param snapshot 캔버스 ID → 사람
     */
    public synchronized void replace(String pod, Map<Long, List<UserRef>> snapshot, long nowNanos) {
        if (snapshot == null || snapshot.isEmpty()) {
            pods.remove(pod);
            return;
        }
        Pod p = touch(pod, nowNanos);
        p.canvases.clear();
        snapshot.forEach((canvasId, users) -> {
            if (canvasId != null && users != null) {
                users.stream().filter(u -> u != null && u.id() != null)
                        .forEach(u -> p.canvases.computeIfAbsent(canvasId, k -> new HashMap<>()).put(u.id(), u));
            }
        });
    }

    /**
     * {@link #TTL_NANOS} 동안 소식이 없는 파드를 지운다.
     *
     * @return 지운 파드들의 접속자
     */
    public synchronized List<Entry> expire(long nowNanos) {
        List<Entry> removed = new ArrayList<>();
        pods.entrySet().removeIf(e -> {
            boolean stale = nowNanos - e.getValue().lastSeenNanos > TTL_NANOS;
            if (stale) {
                removed.addAll(entries(e.getValue()));
            }
            return stale;
        });
        return removed;
    }

    private Pod touch(String pod, long nowNanos) {
        Pod p = pods.computeIfAbsent(pod, k -> new Pod());
        p.lastSeenNanos = nowNanos;
        return p;
    }

    private static List<Entry> entries(Pod p) {
        List<Entry> entries = new ArrayList<>();
        p.canvases.forEach((canvasId, users) -> users.values().forEach(u -> entries.add(new Entry(canvasId, u))));
        return entries;
    }
}
