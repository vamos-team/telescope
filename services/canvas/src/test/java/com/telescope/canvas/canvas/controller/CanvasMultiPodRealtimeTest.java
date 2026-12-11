package com.telescope.canvas.canvas.controller;

import com.telescope.canvas.CanvasApplication;
import com.telescope.canvas.canvas.dto.CanvasCreateRequest;
import com.telescope.canvas.canvas.dto.CanvasEventsRequest;
import com.telescope.canvas.canvas.dto.ShareMember;
import com.telescope.canvas.canvas.entity.CanvasRole;
import com.telescope.canvas.canvas.service.CanvasEventService;
import com.telescope.canvas.canvas.service.CanvasRelayListener;
import com.telescope.canvas.canvas.service.CanvasRelayMessage;
import com.telescope.canvas.canvas.service.CanvasService;
import com.telescope.canvas.canvas.service.StubUserDirectory;
import com.telescope.common.auth.AccessTokenVerifier;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import org.apache.kafka.clients.admin.AdminClient;
import org.apache.kafka.clients.admin.AdminClientConfig;
import org.apache.kafka.clients.admin.NewTopic;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.boot.context.TypeExcludeFilter;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.web.server.context.WebServerApplicationContext;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Primary;
import org.springframework.core.type.classreading.MetadataReader;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.core.type.classreading.MetadataReaderFactory;
import org.springframework.kafka.config.KafkaListenerEndpointRegistry;
import org.springframework.kafka.listener.ContainerProperties;
import org.springframework.kafka.listener.MessageListenerContainer;
import org.springframework.messaging.converter.JacksonJsonMessageConverter;
import org.springframework.messaging.simp.SimpMessageHeaderAccessor;
import org.springframework.messaging.simp.SimpMessageType;
import org.springframework.messaging.simp.broker.SimpleBrokerMessageHandler;
import org.springframework.messaging.simp.stomp.StompFrameHandler;
import org.springframework.messaging.simp.stomp.StompHeaders;
import org.springframework.messaging.simp.stomp.StompSession;
import org.springframework.messaging.simp.stomp.StompSessionHandlerAdapter;
import org.springframework.messaging.support.MessageBuilder;
import org.springframework.web.socket.WebSocketHttpHeaders;
import org.springframework.web.socket.client.standard.StandardWebSocketClient;
import org.springframework.web.socket.messaging.WebSocketStompClient;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.kafka.KafkaContainer;
import org.testcontainers.postgresql.PostgreSQLContainer;

import java.lang.reflect.Type;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * canvas 파드 두 개를 실제 Kafka·PostgreSQL에 붙여 띄우고, 서로 다른 파드에 연결한 사람끼리 변경·커서·접속자·권한 회수를
 * 주고받는지 확인한다(#294, {@code docs/backend/canvas.md} 11.1).
 */
@Testcontainers
class CanvasMultiPodRealtimeTest {

    private static final long WAIT_SECONDS = 10;

    @Container
    static final PostgreSQLContainer POSTGRES = new PostgreSQLContainer("postgres:18");

    // backend-common의 Kafka 통합 테스트와 같은 이유로 컨트롤러 리스너만 컨테이너 안 localhost에 묶는다(kafka.md 7장)
    @Container
    static final KafkaContainer KAFKA = new KafkaContainer("apache/kafka:3.9.0") {
        @Override
        protected void configure() {
            super.configure();
            withEnv("KAFKA_LISTENERS", "PLAINTEXT://0.0.0.0:9092,BROKER://0.0.0.0:9093,CONTROLLER://localhost:9094");
        }
    };

    static ConfigurableApplicationContext podA;
    static ConfigurableApplicationContext podB;
    static final AtomicLong USER_IDS = new AtomicLong(5000);

    /** 두 파드가 쓰는 테스트 인증("user-{id}" → id)과 사용자 조회 스텁. */
    @TestConfiguration
    static class PodTestConfig {
        @Bean
        @Primary
        AccessTokenVerifier testTokenVerifier() {
            return token -> {
                if (token.startsWith("user-")) {
                    return Long.valueOf(token.substring("user-".length()));
                }
                throw new BusinessException(ErrorCode.UNAUTHENTICATED);
            };
        }

        @Bean
        @Primary
        StubUserDirectory stubUserDirectory() {
            return new StubUserDirectory();
        }
    }

    /**
     * 테스트 소스의 설정 클래스({@code @TestConfiguration}, 테스트 클래스 안의 설정)가 컴포넌트 스캔으로 섞여 들어오지 않게 한다.
     * {@code @SpringBootTest}가 해 주는 일을 직접 띄우는 두 앱에도 한다.
     */
    static class ExcludeTestTypes extends TypeExcludeFilter {
        @Override
        public boolean match(MetadataReader reader, MetadataReaderFactory factory) {
            String name = reader.getClassMetadata().getClassName();
            String outer = name.contains("$") ? name.substring(0, name.indexOf('$')) : name;
            return outer.endsWith("Test") || outer.endsWith("Tests")
                    || reader.getAnnotationMetadata().hasAnnotation(TestConfiguration.class.getName());
        }

        @Override
        public boolean equals(Object o) {
            return o instanceof ExcludeTestTypes;
        }

        @Override
        public int hashCode() {
            return ExcludeTestTypes.class.hashCode();
        }
    }

    @BeforeAll
    static void startPods() throws Exception {
        try (AdminClient admin = AdminClient.create(Map.of(AdminClientConfig.BOOTSTRAP_SERVERS_CONFIG, KAFKA.getBootstrapServers()))) {
            admin.createTopics(List.of(new NewTopic(CanvasRelayMessage.TOPIC, 3, (short) 1))).all().get(30, TimeUnit.SECONDS);
        }
        podA = pod("create");   // 스키마는 처음 뜨는 파드가 만든다
        podB = pod("none");
        awaitAssigned(podA);
        awaitAssigned(podB);
    }

    @AfterAll
    static void stopPods() {
        if (podB != null) {
            podB.close();
        }
        if (podA != null) {
            podA.close();
        }
    }

    private static ConfigurableApplicationContext pod(String ddl) {
        return new SpringApplicationBuilder(CanvasApplication.class, PodTestConfig.class)
                .initializers(ctx -> ctx.getBeanFactory().registerSingleton("excludeTestTypes", new ExcludeTestTypes()))
                .run("--server.port=0",
                        "--spring.datasource.url=" + POSTGRES.getJdbcUrl(),
                        "--spring.datasource.username=" + POSTGRES.getUsername(),
                        "--spring.datasource.password=" + POSTGRES.getPassword(),
                        "--spring.jpa.hibernate.ddl-auto=" + ddl,
                        "--spring.kafka.bootstrap-servers=" + KAFKA.getBootstrapServers(),
                        // 주기 재확인(운영 30초)이 끼어들지 않게 길게 둔다. 놓친 회수는 변경을 보낼 때의 확인으로 막히는지 본다
                        "--app.realtime.access-recheck-interval=PT1H");
    }

    /** 중계 리스너가 파티션을 받을 때까지 기다린다(최신부터 읽으므로 받기 전에 보낸 메시지는 오지 않는다). */
    private static void awaitAssigned(ConfigurableApplicationContext pod) throws InterruptedException {
        KafkaListenerEndpointRegistry registry = pod.getBean(KafkaListenerEndpointRegistry.class);
        for (int i = 0; i < 300; i++) {
            if (registry.getListenerContainers().stream().map(MessageListenerContainer::getAssignedPartitions)
                    .allMatch(p -> p != null && p.size() == 3)) {
                return;
            }
            TimeUnit.MILLISECONDS.sleep(100);
        }
        throw new AssertionError("중계 리스너가 파티션을 받지 못했습니다");
    }

    WebSocketStompClient client;
    final List<StompSession> sessions = new ArrayList<>();
    Long owner;
    Long editor;
    Long viewer;
    Long canvasId;
    UUID card;

    @BeforeEach
    void setUp() {
        client = new WebSocketStompClient(new StandardWebSocketClient());
        client.setMessageConverter(new JacksonJsonMessageConverter());
        owner = USER_IDS.incrementAndGet();
        editor = USER_IDS.incrementAndGet();
        viewer = USER_IDS.incrementAndGet();
        CanvasService canvasService = podA.getBean(CanvasService.class);
        canvasId = canvasService.create(owner, new CanvasCreateRequest("다중 파드", "2026년 1분기", List.of())).id();
        canvasService.replaceShares(canvasId, owner, List.of(
                new ShareMember(editor, CanvasRole.EDIT), new ShareMember(viewer, CanvasRole.VIEW)));
        card = UUID.randomUUID();
        podA.getBean(CanvasEventService.class).apply(canvasId, owner, batch(event("add_card", "cardId", card.toString(),
                "tableId", "SKT_2026Q1_is", "rows", List.of(1), "cols", List.of(0))));
    }

    @AfterEach
    void tearDown() {
        sessions.forEach(s -> {
            if (s.isConnected()) {
                s.disconnect();
            }
        });
    }

    @Test
    void 중계_수신은_묶음_단위로_커밋한다() {
        MessageListenerContainer relay = podA.getBean(KafkaListenerEndpointRegistry.class)
                .getListenerContainer(CanvasRelayListener.LISTENER_ID);
        assertThat(relay.getContainerProperties().getAckMode()).isEqualTo(ContainerProperties.AckMode.BATCH);
        assertThat(relay.getGroupId()).startsWith("canvas-realtime-");
    }

    @Test
    void 한_파드에서_저장한_변경을_다른_파드의_구독자가_받는다() throws Exception {
        BlockingQueue<Map<String, Object>> onB = subscribe(connect(podB, viewer), topic("events"));
        awaitSubscribers(podB, topic("events"), 1);

        long saved = podA.getBean(CanvasEventService.class).apply(canvasId, owner,
                batch(event("move_card", "cardId", card.toString(), "x", 10, "y", 20))).lastSeq();

        // 준비 단계에서 저장한 앞 번호가 중계로 늦게 올 수 있다(화면은 아는 번호보다 큰 것만 적용). 저장한 번호를 기다린다
        Map<String, Object> received = null;
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(WAIT_SECONDS);
        while (System.nanoTime() < deadline) {
            Map<String, Object> m = onB.poll(200, TimeUnit.MILLISECONDS);
            if (m != null && ((Number) m.get("lastSeq")).longValue() == saved) {
                received = m;
                break;
            }
        }
        assertThat(received).isNotNull();
        assertThat(((Map<?, ?>) received.get("author")).get("id")).isEqualTo(owner.intValue());
    }

    @Test
    void 한_파드에_보낸_커서를_다른_파드의_구독자가_받는다() throws Exception {
        StompSession onA = connect(podA, editor);
        subscribe(onA, topic("cursors"));
        BlockingQueue<Map<String, Object>> onB = subscribe(connect(podB, viewer), topic("cursors"));
        awaitSubscribers(podA, topic("cursors"), 1);
        awaitSubscribers(podB, topic("cursors"), 1);

        onA.send("/app/canvases/" + canvasId + "/cursor", Map.of("x", 1.5, "y", 2.5));

        Map<String, Object> received = onB.poll(WAIT_SECONDS, TimeUnit.SECONDS);
        assertThat(received).isNotNull();
        assertThat(((Map<?, ?>) received.get("user")).get("id")).isEqualTo(editor.intValue());
        assertThat(received.get("x")).isEqualTo(1.5);
    }

    @Test
    void 한_파드에_보낸_보고_있는_영역을_다른_파드의_구독자가_받는다() throws Exception {
        StompSession onA = connect(podA, editor);
        subscribe(onA, topic("viewports"));
        BlockingQueue<Map<String, Object>> onB = subscribe(connect(podB, viewer), topic("viewports"));
        awaitSubscribers(podA, topic("viewports"), 1);
        awaitSubscribers(podB, topic("viewports"), 1);

        onA.send("/app/canvases/" + canvasId + "/viewport", Map.of("x", 10.0, "y", 20.0, "width", 800.0, "height", 450.0,
                "lens", Map.of("cardId", "6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c")));

        Map<String, Object> received = onB.poll(WAIT_SECONDS, TimeUnit.SECONDS);
        assertThat(received).isNotNull();
        assertThat(((Map<?, ?>) received.get("user")).get("id")).isEqualTo(editor.intValue());
        assertThat(received).containsEntry("width", 800.0).containsEntry("height", 450.0);
        assertThat(received.get("lens")).isEqualTo(Map.of("cardId", "6f1d2c3b-4a5e-4f60-8b7c-9d0e1f2a3b4c"));  // 돋보기 상태도 다른 파드로 간다(#966)
    }

    @Test
    void 접속자는_모든_파드를_합쳐_보고_한_사람이_두_파드에_있으면_마지막_창이_닫힐_때만_나간다() throws Exception {
        // owner는 A에서 접속자를 본다
        BlockingQueue<Map<String, Object>> ownerSees = subscribe(connect(podA, owner), topic("presence"));
        awaitSubscribers(podA, topic("presence"), 1);

        // editor가 B에 들어오면 A의 owner가 들어옴을 받는다
        StompSession editorOnB = connect(podB, editor);
        subscribe(editorOnB, topic("presence"));
        assertThat(next(ownerSees, "join", editor)).isTrue();

        // B에 새로 붙은 viewer가 처음 받는 접속자 목록에 A의 owner가 있다(다른 파드 접속자 합침)
        StompSession viewerOnB = connect(podB, viewer);
        BlockingQueue<Map<String, Object>> snapshot = subscribe(viewerOnB, "/app/canvases/" + canvasId + "/presence");
        Map<String, Object> users = snapshot.poll(WAIT_SECONDS, TimeUnit.SECONDS);
        assertThat(users).isNotNull();
        assertThat(ids(users)).contains(owner, editor);

        // editor가 A에도 창을 열면(이미 B에 있음) owner는 들어옴을 또 받지 않는다
        StompSession editorOnA = connect(podA, editor);
        subscribe(editorOnA, topic("presence"));
        awaitSubscribers(podA, topic("presence"), 2);

        // B의 창을 닫아도 A에 남아 있으므로 나감이 오지 않는다
        editorOnB.disconnect();
        // A의 마지막 창을 닫으면 나감이 온다
        TimeUnit.MILLISECONDS.sleep(500);
        editorOnA.disconnect();

        // 들어옴 뒤로 editor에 대해 받은 것은 A의 마지막 창이 닫힐 때의 나감 하나뿐이다
        List<Map<String, Object>> after = drain(ownerSees, 1).stream()
                .filter(m -> ((Map<?, ?>) m.get("user")).get("id").equals(editor.intValue())).toList();
        assertThat(after).extracting(m -> m.get("type")).containsExactly("leave");
    }

    @Test
    void 다른_파드에서_공유가_풀리면_이_파드의_구독도_끊긴다() throws Exception {
        StompSession viewerOnB = connect(podB, viewer);
        BlockingQueue<Map<String, Object>> events = subscribe(viewerOnB, topic("events"));
        BlockingQueue<Map<String, Object>> notices = subscribe(viewerOnB, "/user/queue/canvases");
        awaitSubscribers(podB, topic("events"), 1);
        TimeUnit.MILLISECONDS.sleep(300); // 개인 알림 구독 등록

        // A에서 viewer의 공유를 푼다
        podA.getBean(CanvasService.class).replaceShares(canvasId, owner, List.of(new ShareMember(editor, CanvasRole.EDIT)));

        Map<String, Object> notice = notices.poll(WAIT_SECONDS, TimeUnit.SECONDS);
        assertThat(notice).isNotNull();
        assertThat(notice.get("type")).isEqualTo("revoked");

        // 공유를 푸는 변경(set_share) 자체는 회수 직전에 올 수 있다(파드 하나일 때와 같다). 그것을 비운 뒤,
        // 이후 A에서 저장한 변경은 B의 viewer에게 가지 않는다
        TimeUnit.MILLISECONDS.sleep(500);
        events.clear();
        podA.getBean(CanvasEventService.class).apply(canvasId, owner,
                batch(event("move_card", "cardId", card.toString(), "x", 30, "y", 40)));
        assertThat(events.poll(2, TimeUnit.SECONDS)).isNull();
    }

    @Test
    void 권한_회수_중계를_놓쳐도_다음_변경을_보내기_전에_구독이_끊긴다() throws Exception {
        StompSession viewerOnB = connect(podB, viewer);
        BlockingQueue<Map<String, Object>> events = subscribe(viewerOnB, topic("events"));
        BlockingQueue<Map<String, Object>> notices = subscribe(viewerOnB, "/user/queue/canvases");
        awaitSubscribers(podB, topic("events"), 1);
        TimeUnit.MILLISECONDS.sleep(300); // 개인 알림 구독 등록

        // 공유 변경 이벤트 없이 DB에서 공유를 지운다(권한 회수 중계 메시지를 놓친 것과 같다)
        podA.getBean(JdbcTemplate.class).update("delete from canvas_share where canvas_id = ? and user_id = ?", canvasId, viewer);

        // 곧바로 A에서 변경을 저장한다. B는 보내기 전에 권한을 확인해 viewer를 끊고, 변경은 보내지 않는다
        podA.getBean(CanvasEventService.class).apply(canvasId, owner,
                batch(event("move_card", "cardId", card.toString(), "x", 50, "y", 60)));

        Map<String, Object> notice = notices.poll(WAIT_SECONDS, TimeUnit.SECONDS);
        assertThat(notice).isNotNull();
        assertThat(notice.get("type")).isEqualTo("revoked");
        assertThat(events.poll(2, TimeUnit.SECONDS)).isNull();
    }

    // ---------- 도우미 ----------

    private String topic(String channel) {
        return "/topic/canvases/" + canvasId + "/" + channel;
    }

    private StompSession connect(ConfigurableApplicationContext pod, Long userId) throws Exception {
        int port = ((WebServerApplicationContext) pod).getWebServer().getPort();
        StompHeaders headers = new StompHeaders();
        headers.add("Authorization", "Bearer user-" + userId);
        StompSession session = client.connectAsync("ws://localhost:" + port + "/api/v1/ws", new WebSocketHttpHeaders(),
                headers, new StompSessionHandlerAdapter() {
                }).get(WAIT_SECONDS, TimeUnit.SECONDS);
        sessions.add(session);
        return session;
    }

    private static BlockingQueue<Map<String, Object>> subscribe(StompSession session, String destination) {
        BlockingQueue<Map<String, Object>> queue = new LinkedBlockingQueue<>();
        session.subscribe(destination, new StompFrameHandler() {
            @Override
            public Type getPayloadType(StompHeaders headers) {
                return LinkedHashMap.class;
            }

            @Override
            @SuppressWarnings("unchecked")
            public void handleFrame(StompHeaders headers, Object payload) {
                queue.add((Map<String, Object>) payload);
            }
        });
        return queue;
    }

    /** 그 파드 브로커에 이 주소의 구독이 count개 이상 등록될 때까지 기다린다. */
    private static void awaitSubscribers(ConfigurableApplicationContext pod, String destination, int count)
            throws InterruptedException {
        SimpleBrokerMessageHandler broker = pod.getBean(SimpleBrokerMessageHandler.class);
        SimpMessageHeaderAccessor accessor = SimpMessageHeaderAccessor.create(SimpMessageType.MESSAGE);
        accessor.setDestination(destination);
        accessor.setLeaveMutable(true);
        var message = MessageBuilder.createMessage(new byte[0], accessor.getMessageHeaders());
        for (int i = 0; i < 100; i++) {
            if (broker.getSubscriptionRegistry().findSubscriptions(message).size() >= count) {
                return;
            }
            TimeUnit.MILLISECONDS.sleep(50);
        }
        throw new AssertionError("구독이 등록되지 않았습니다: " + destination);
    }

    /** 큐에서 이 사람의 이 종류 접속자 메시지가 올 때까지 기다린다. */
    private static boolean next(BlockingQueue<Map<String, Object>> queue, String type, Long userId) throws InterruptedException {
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(WAIT_SECONDS);
        while (System.nanoTime() < deadline) {
            Map<String, Object> m = queue.poll(200, TimeUnit.MILLISECONDS);
            if (m != null && type.equals(m.get("type")) && ((Map<?, ?>) m.get("user")).get("id").equals(userId.intValue())) {
                return true;
            }
        }
        return false;
    }

    /** 최소 count개를 기다린 뒤, 1초 더 들어오는 것까지 모은다(오지 말아야 할 메시지를 잡으려고). */
    private static List<Map<String, Object>> drain(BlockingQueue<Map<String, Object>> queue, int count) throws InterruptedException {
        List<Map<String, Object>> got = new ArrayList<>();
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(WAIT_SECONDS);
        while (got.size() < count && System.nanoTime() < deadline) {
            Map<String, Object> m = queue.poll(200, TimeUnit.MILLISECONDS);
            if (m != null) {
                got.add(m);
            }
        }
        Map<String, Object> m;
        while ((m = queue.poll(1, TimeUnit.SECONDS)) != null) {
            got.add(m);
        }
        return got;
    }

    @SuppressWarnings("unchecked")
    private static List<Long> ids(Map<String, Object> snapshot) {
        return ((List<Map<String, Object>>) snapshot.get("users")).stream()
                .map(u -> ((Number) u.get("id")).longValue()).toList();
    }

    private static CanvasEventsRequest batch(Map<String, Object> event) {
        return new CanvasEventsRequest(UUID.randomUUID(), List.of(event));
    }

    private static Map<String, Object> event(String type, Object... kv) {
        Map<String, Object> e = new LinkedHashMap<>();
        e.put("type", type);
        for (int i = 0; i < kv.length; i += 2) {
            e.put((String) kv[i], kv[i + 1]);
        }
        return e;
    }
}
