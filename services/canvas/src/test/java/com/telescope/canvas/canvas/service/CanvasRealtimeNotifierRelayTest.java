package com.telescope.canvas.canvas.service;

import com.telescope.canvas.canvas.dto.CanvasEventsMessage;
import com.telescope.canvas.canvas.dto.CanvasUserNotice;
import com.telescope.canvas.canvas.dto.CursorMessage;
import com.telescope.canvas.canvas.dto.PresenceMessage;
import com.telescope.canvas.canvas.dto.UserRef;
import com.telescope.canvas.canvas.dto.ViewportLens;
import com.telescope.canvas.canvas.dto.ViewportMessage;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.beans.factory.support.StaticListableBeanFactory;
import org.springframework.messaging.simp.SimpMessagingTemplate;

import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyMap;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

/** 파드 간 중계에서 알림기가 무엇을 자기 파드에 보내고 무엇을 중계하는지(#294, canvas.md 11.1 M1·M5). */
class CanvasRealtimeNotifierRelayTest {

    static final Long CANVAS = 10L;
    static final String PRESENCE_TOPIC = CanvasDestination.topicOf(CANVAS, CanvasDestination.PRESENCE);

    SimpMessagingTemplate messaging = mock(SimpMessagingTemplate.class);
    CanvasRealtimeRegistry registry = new CanvasRealtimeRegistry();
    RemotePresence remote = new RemotePresence();
    CanvasInstance instance = new CanvasInstance();
    CanvasRelay relay = mock(CanvasRelay.class);
    CanvasAccessService access = mock(CanvasAccessService.class);
    CanvasRealtimeNotifier notifier;

    UserRef kim = new UserRef(1L, "김", "팀");
    UserRef lee = new UserRef(2L, "이", "팀");

    @BeforeEach
    void setUp() {
        notifier = new CanvasRealtimeNotifier(messaging, registry, remote, instance,
                new StaticListableBeanFactory(Map.of("relay", relay)).getBeanProvider(CanvasRelay.class), access);
    }

    private void localPresence(String session, UserRef user) {
        registry.add(new CanvasRealtimeRegistry.Subscription(session, "s-" + session, CANVAS, user, CanvasDestination.PRESENCE));
    }

    private CanvasRelayMessage relayed() {
        ArgumentCaptor<CanvasRelayMessage> captor = ArgumentCaptor.forClass(CanvasRelayMessage.class);
        verify(relay).publish(captor.capture());
        return captor.getValue();
    }

    @Test
    void 커밋된_변경은_자기_파드에_보내고_자기_실행_ID로_중계한다() {
        notifier.onEventsCommitted(new CanvasEventsCommitted(CANVAS, 3, 3, UUID.randomUUID(), kim,
                List.of(Map.of("type", "move_card")), Map.of(), "stela"));

        verify(messaging).convertAndSend(eq(CanvasDestination.topicOf(CANVAS, CanvasDestination.EVENTS)), any(CanvasEventsMessage.class), anyMap());
        CanvasRelayMessage sent = relayed();
        assertThat(sent.events().source()).isEqualTo("stela");  // 다른 파드도 출처를 받는다(#561)
        assertThat(sent.kind()).isEqualTo(CanvasRelayMessage.EVENTS);
        assertThat(sent.origin()).isEqualTo(instance.id());
        assertThat(sent.key()).isEqualTo("10");
        assertThat(sent.savedAt()).isNotNull();  // 받는 파드가 전달 지연을 잰다(#295)
    }

    @Test
    void 다른_파드의_변경과_커서는_자기_파드에만_보내고_다시_중계하지_않는다() {
        CanvasEventsMessage events = new CanvasEventsMessage(4, 4, UUID.randomUUID(), kim, List.of(), Map.of(), "web");
        notifier.onRemote(CanvasRelayMessage.events("other", CANVAS, events, 1L));
        notifier.onRemote(CanvasRelayMessage.cursor("other", CANVAS, new CursorMessage(kim, 1, 2)));
        notifier.onRemote(CanvasRelayMessage.viewport("other", CANVAS, new ViewportMessage(kim, 0, 0, 800, 600)));

        verify(messaging).convertAndSend(eq(CanvasDestination.topicOf(CANVAS, CanvasDestination.EVENTS)), eq((Object) events), anyMap());
        verify(messaging).convertAndSend(eq(CanvasDestination.topicOf(CANVAS, CanvasDestination.CURSORS)), any(CursorMessage.class));
        verify(messaging).convertAndSend(eq(CanvasDestination.topicOf(CANVAS, CanvasDestination.VIEWPORTS)), any(ViewportMessage.class));
        verifyNoInteractions(relay);
    }

    @Test
    void 다른_파드에_있는_사람이_이_파드에_들어오면_화면에는_알리지_않고_중계만_한다() {
        remote.join("other", CANVAS, kim, 0);

        notifier.presence(CANVAS, CanvasRealtimeNotifier.JOIN, kim);

        verify(messaging, never()).convertAndSend(eq(PRESENCE_TOPIC), any(Object.class));
        assertThat(relayed().presenceType()).isEqualTo(CanvasRealtimeNotifier.JOIN);
    }

    @Test
    void 다른_파드의_들어옴은_모든_파드를_통틀어_처음일_때만_알린다() {
        notifier.onRemote(CanvasRelayMessage.presence("a", CANVAS, CanvasRealtimeNotifier.JOIN, kim));
        notifier.onRemote(CanvasRelayMessage.presence("b", CANVAS, CanvasRealtimeNotifier.JOIN, kim)); // 같은 사람, 다른 파드
        localPresence("s1", lee);
        notifier.onRemote(CanvasRelayMessage.presence("a", CANVAS, CanvasRealtimeNotifier.JOIN, lee)); // 이미 이 파드에 있음

        verify(messaging, times(1)).convertAndSend(PRESENCE_TOPIC, (Object) new PresenceMessage(CanvasRealtimeNotifier.JOIN, kim));
        verify(messaging, never()).convertAndSend(PRESENCE_TOPIC, (Object) new PresenceMessage(CanvasRealtimeNotifier.JOIN, lee));
    }

    @Test
    void 다른_파드의_나감은_어디에도_없게_될_때만_알린다() {
        localPresence("s1", kim);
        notifier.onRemote(CanvasRelayMessage.presence("a", CANVAS, CanvasRealtimeNotifier.JOIN, kim));
        notifier.onRemote(CanvasRelayMessage.presence("a", CANVAS, CanvasRealtimeNotifier.LEAVE, kim)); // 이 파드에 아직 있음
        notifier.onRemote(CanvasRelayMessage.presence("a", CANVAS, CanvasRealtimeNotifier.JOIN, lee));
        notifier.onRemote(CanvasRelayMessage.presence("a", CANVAS, CanvasRealtimeNotifier.LEAVE, lee));

        verify(messaging, never()).convertAndSend(PRESENCE_TOPIC, (Object) new PresenceMessage(CanvasRealtimeNotifier.LEAVE, kim));
        verify(messaging).convertAndSend(PRESENCE_TOPIC, (Object) new PresenceMessage(CanvasRealtimeNotifier.LEAVE, lee));
    }

    @Test
    void 전체_목록은_바뀐_사람만_알리고_접속자_목록에_합친다() {
        notifier.onRemote(CanvasRelayMessage.sync("a", Map.of(CANVAS, List.of(kim))));
        notifier.onRemote(CanvasRelayMessage.sync("a", Map.of(CANVAS, List.of(lee))));

        verify(messaging).convertAndSend(PRESENCE_TOPIC, (Object) new PresenceMessage(CanvasRealtimeNotifier.JOIN, kim));
        verify(messaging).convertAndSend(PRESENCE_TOPIC, (Object) new PresenceMessage(CanvasRealtimeNotifier.LEAVE, kim));
        verify(messaging).convertAndSend(PRESENCE_TOPIC, (Object) new PresenceMessage(CanvasRealtimeNotifier.JOIN, lee));

        localPresence("s1", kim);
        assertThat(notifier.presentUsers(CANVAS)).containsExactly(kim, lee);
    }

    @Test
    void 소식이_끊긴_파드의_사람은_나감으로_알린다() {
        remote.join("gone", CANVAS, kim, 0);

        notifier.expireRemote(RemotePresence.TTL_NANOS + 1);

        verify(messaging).convertAndSend(PRESENCE_TOPIC, (Object) new PresenceMessage(CanvasRealtimeNotifier.LEAVE, kim));
    }

    @Test
    void 다른_파드의_권한_회수는_이_파드의_구독을_끊고_알린다() {
        localPresence("s1", kim);

        notifier.onRemote(CanvasRelayMessage.access("other", new CanvasAccessChanged(CANVAS, Set.of(kim.id()), Map.of(), false)));

        assertThat(registry.isSubscribed("s1", CANVAS)).isFalse();
        verify(messaging).convertAndSendToUser("1", "/queue/canvases", new CanvasUserNotice("revoked", CANVAS, null));
        // 이 파드에서 완전히 나간 것은 다른 파드에 중계한다(권한 회수 자체는 다시 중계하지 않는다)
        CanvasRelayMessage sent = relayed();
        assertThat(sent.kind()).isEqualTo(CanvasRelayMessage.PRESENCE);
        assertThat(sent.presenceType()).isEqualTo(CanvasRealtimeNotifier.LEAVE);
    }

    @Test
    void 접속자_요청을_받으면_자기_전체_목록을_보낸다() {
        localPresence("s1", kim);

        notifier.onRemote(CanvasRelayMessage.syncRequest("other"));

        CanvasRelayMessage sent = relayed();
        assertThat(sent.kind()).isEqualTo(CanvasRelayMessage.SYNC);
        assertThat(sent.presence()).containsEntry(CANVAS, List.of(kim));
    }

    @Test
    void 중계가_꺼져_있으면_자기_파드에만_보낸다() {
        CanvasRealtimeNotifier local = new CanvasRealtimeNotifier(messaging, registry, remote, instance,
                new StaticListableBeanFactory().getBeanProvider(CanvasRelay.class), access);

        local.cursor(CANVAS, kim, 1, 2);

        verify(messaging).convertAndSend(eq(CanvasDestination.topicOf(CANVAS, CanvasDestination.CURSORS)), any(CursorMessage.class));
        verify(messaging, never()).convertAndSendToUser(anyString(), anyString(), any());
    }

    @Test
    void 권한_재확인에서_권한을_잃은_사람의_구독을_끊고_알린다() {
        localPresence("s1", kim);
        localPresence("s2", lee);
        when(access.lostAccess(eq(CANVAS), any())).thenReturn(new CanvasAccessService.AccessLoss(Set.of(kim.id()), false));

        notifier.recheckAccess();

        assertThat(registry.isSubscribed("s1", CANVAS)).isFalse();
        assertThat(registry.isSubscribed("s2", CANVAS)).isTrue();
        verify(messaging).convertAndSendToUser("1", "/queue/canvases", new CanvasUserNotice("revoked", CANVAS, null));
        verify(messaging).convertAndSend(PRESENCE_TOPIC, (Object) new PresenceMessage(CanvasRealtimeNotifier.LEAVE, kim));
    }

    @Test
    void 권한_재확인에서_모두_권한이_있으면_아무것도_하지_않는다() {
        localPresence("s1", kim);
        when(access.lostAccess(eq(CANVAS), any())).thenReturn(new CanvasAccessService.AccessLoss(Set.of(), false));

        notifier.recheckAccess();

        assertThat(registry.isSubscribed("s1", CANVAS)).isTrue();
        verifyNoInteractions(messaging);
    }

    @Test
    void 다른_파드의_변경을_보내기_전에_구독자의_권한을_확인해_회수된_사람을_끊는다() {
        localPresence("s1", kim);
        localPresence("s2", lee);
        when(access.lostAccess(eq(CANVAS), any())).thenReturn(new CanvasAccessService.AccessLoss(Set.of(kim.id()), false));
        CanvasEventsMessage events = new CanvasEventsMessage(5, 5, UUID.randomUUID(), lee, List.of(), Map.of(), "web");

        notifier.onRemote(CanvasRelayMessage.events("other", CANVAS, events, 1L));

        // 회수 처리(구독 삭제·알림)가 변경 전송보다 먼저다. 보내는 쪽 필터가 끊긴 구독에는 변경을 보내지 않는다
        assertThat(registry.isSubscribed("s1", CANVAS)).isFalse();
        assertThat(registry.isSubscribed("s2", CANVAS)).isTrue();
        org.mockito.InOrder order = org.mockito.Mockito.inOrder(messaging);
        order.verify(messaging).convertAndSendToUser("1", "/queue/canvases", new CanvasUserNotice("revoked", CANVAS, null));
        order.verify(messaging).convertAndSend(eq(CanvasDestination.topicOf(CANVAS, CanvasDestination.EVENTS)), eq((Object) events), anyMap());
    }

    @Test
    void 같은_사람이_함께_만료된_두_파드에_있었으면_나감은_한_번만_간다() {
        remote.join("a", CANVAS, kim, 0);
        remote.join("b", CANVAS, kim, 0);

        notifier.expireRemote(RemotePresence.TTL_NANOS + 1);

        verify(messaging, times(1)).convertAndSend(PRESENCE_TOPIC, (Object) new PresenceMessage(CanvasRealtimeNotifier.LEAVE, kim));
    }

    @Test
    void 중계_토픽은_토픽_규약을_따른다() {
        assertThat(com.telescope.common.event.Topics.isValid(CanvasRelayMessage.TOPIC)).isTrue();
        assertThat(CanvasRelayMessage.TOPIC).isEqualTo(com.telescope.common.event.Topics.of("canvas", "realtime"));
    }

    @Test
    void 출처_칸이_생기기_전_파드가_보낸_중계_메시지도_읽고_출처는_비어_있다() {
        // 배포 중 예전 파드가 보낸 메시지: events 안에 source가 없다
        String old = """
                {"eventId":"e1","eventType":"events","eventVersion":1,"occurredAt":"2026-12-08T00:00:00Z","traceId":null,
                 "payload":{"origin":"old-pod","kind":"events","canvasId":%d,
                            "events":{"firstSeq":4,"lastSeq":4,"requestId":"%s","events":[],"textVersions":{}}}}
                """.formatted(CANVAS, UUID.randomUUID());

        CanvasRelayMessage read = com.telescope.common.event.EventJson.read(old).payloadAs(CanvasRelayMessage.class);

        assertThat(read.events().firstSeq()).isEqualTo(4);
        assertThat(read.events().source()).isNull();  // 화면은 비어 있으면 web으로 본다(api-spec 5.5)
    }

    @Test
    void 보고_있는_영역은_자기_파드에_보내고_중계하며_예전_파드가_보낸_메시지에는_영역_칸이_없다() {
        ViewportMessage viewport = new ViewportMessage(kim, -10, 20, 1600, 900);

        notifier.viewport(CANVAS, viewport);

        verify(messaging).convertAndSend(CanvasDestination.topicOf(CANVAS, CanvasDestination.VIEWPORTS), viewport);
        CanvasRelayMessage sent = relayed();
        assertThat(sent.kind()).isEqualTo(CanvasRelayMessage.VIEWPORT);
        assertThat(sent.key()).isEqualTo(String.valueOf(CANVAS));  // 같은 캔버스 메시지는 순서대로
        assertThat(sent.viewport()).isEqualTo(viewport);

        String old = """
                {"eventId":"e2","eventType":"cursor","eventVersion":1,"occurredAt":"2026-12-09T00:00:00Z","traceId":null,
                 "payload":{"origin":"old-pod","kind":"cursor","canvasId":%d,"cursor":{"user":{"id":3},"x":1,"y":2}}}
                """.formatted(CANVAS);
        CanvasRelayMessage read = com.telescope.common.event.EventJson.read(old).payloadAs(CanvasRelayMessage.class);
        assertThat(read.cursor().x()).isEqualTo(1);
        assertThat(read.viewport()).isNull();
    }

    @Test
    void 영역에_실린_돋보기_상태는_중계되고_돋보기_칸이_없는_예전_파드_메시지도_읽는다() {
        // #966: 새 파드는 lens를 싣고, 예전 파드가 보낸 영역(lens 없음)은 돋보기 없음으로 읽는다
        ViewportMessage withLens = new ViewportMessage(kim, 0, 0, 800, 600, new ViewportLens("6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c"));
        notifier.viewport(CANVAS, withLens);
        assertThat(relayed().viewport().lens().cardId()).isEqualTo("6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c");

        String oldPod = """
                {"eventId":"e3","eventType":"viewport","eventVersion":1,"occurredAt":"2026-12-09T00:00:00Z","traceId":null,
                 "payload":{"origin":"old-pod","kind":"viewport","canvasId":%d,
                            "viewport":{"user":{"id":3},"x":1,"y":2,"width":800,"height":600}}}
                """.formatted(CANVAS);
        CanvasRelayMessage read = com.telescope.common.event.EventJson.read(oldPod).payloadAs(CanvasRelayMessage.class);
        assertThat(read.viewport().width()).isEqualTo(800);
        assertThat(read.viewport().lens()).isNull();

        String newPod = """
                {"eventId":"e4","eventType":"viewport","eventVersion":1,"occurredAt":"2026-12-09T00:00:00Z","traceId":null,
                 "payload":{"origin":"new-pod","kind":"viewport","canvasId":%d,
                            "viewport":{"user":{"id":3},"x":1,"y":2,"width":800,"height":600,"lens":{"cardId":"6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c"}}}}
                """.formatted(CANVAS);
        assertThat(com.telescope.common.event.EventJson.read(newPod).payloadAs(CanvasRelayMessage.class).viewport().lens())
                .isEqualTo(new ViewportLens("6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c"));
    }
}
