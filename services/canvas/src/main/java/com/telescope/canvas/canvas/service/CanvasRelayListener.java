package com.telescope.canvas.canvas.service;

import com.telescope.common.event.ConditionalOnKafka;
import com.telescope.common.event.EventJson;
import jakarta.annotation.PreDestroy;
import lombok.extern.slf4j.Slf4j;
import org.apache.kafka.common.TopicPartition;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Lazy;
import org.springframework.context.event.EventListener;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.kafka.config.ContainerPostProcessor;
import org.springframework.kafka.listener.AbstractMessageListenerContainer;
import org.springframework.kafka.listener.ConsumerSeekAware;
import org.springframework.kafka.listener.ContainerProperties;
import org.springframework.scheduling.TaskScheduler;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.util.Map;
import java.util.concurrent.ScheduledFuture;

/**
 * 다른 canvas 파드에서 중계한 실시간 메시지를 받고, 이 파드의 접속자를 주기적으로 알린다(#294, canvas.md 11.1).
 * Kafka 주소가 있을 때만 켜진다(M6).
 *
 * <ul>
 *   <li>컨슈머 그룹은 파드마다 다르고(모든 파드가 모든 메시지를 받음), 지난 메시지는 읽지 않는다(M3)</li>
 *   <li>파티션을 받으면 다른 파드들에게 접속자 전체를 요청한다. 받기 전에 요청하면 답을 놓칠 수 있다(최신부터 읽으므로)</li>
 *   <li>10초마다 자기 접속자 전체를 보내고, 소식이 끊긴 파드를 지운다. 내려갈 때 빈 목록을 보낸다(M5)</li>
 *   <li>30초마다(설정 {@code app.realtime.access-recheck-interval}) 이 파드 구독자의 권한을 다시 확인한다(M7)</li>
 * </ul>
 */
@Slf4j
@Component
@ConditionalOnKafka
public class CanvasRelayListener implements ConsumerSeekAware {

    public static final String LISTENER_ID = "canvas-relay";
    static final Duration SYNC_INTERVAL = Duration.ofSeconds(10);

    private final CanvasRealtimeNotifier notifier;
    private final CanvasInstance instance;
    private final TaskScheduler scheduler;
    private final Duration accessRecheckInterval;
    private ScheduledFuture<?> syncTask;
    private ScheduledFuture<?> accessTask;

    /** 주기 작업은 메모리 브로커의 스케줄러를 함께 쓴다. {@code @EnableScheduling}을 켜면 앱 전체가 그 스케줄러를 쓰게 되어 피했다. */
    public CanvasRelayListener(CanvasRealtimeNotifier notifier, CanvasInstance instance,
                               @Lazy @Qualifier("messageBrokerTaskScheduler") TaskScheduler scheduler,
                               @Value("${app.realtime.access-recheck-interval:PT30S}") Duration accessRecheckInterval) {
        this.notifier = notifier;
        this.instance = instance;
        this.scheduler = scheduler;
        this.accessRecheckInterval = accessRecheckInterval;
    }

    /** 다른 파드의 메시지를 이 파드 구독자에게 보낸다. 자기가 보낸 것과 읽을 수 없는 것은 버린다. */
    @KafkaListener(id = LISTENER_ID, topics = CanvasRelayMessage.TOPIC, groupId = "canvas-realtime-#{@canvasInstance.id()}",
            properties = "auto.offset.reset=latest", containerPostProcessor = "relayBatchAck")
    public void onMessage(String value) {
        CanvasRelayMessage message;
        try {
            message = EventJson.read(value).payloadAs(CanvasRelayMessage.class);
        } catch (RuntimeException e) {
            log.warn("canvas 중계 메시지를 읽지 못해 버린다: reason={}", e.getClass().getSimpleName());
            return;
        }
        if (message == null || message.kind() == null || instance.id().equals(message.origin())) {
            return;
        }
        notifier.onRemote(message);
    }

    @Bean
    static ContainerPostProcessor<String, String, AbstractMessageListenerContainer<String, String>> relayBatchAck() {
        return container -> container.getContainerProperties().setAckMode(ContainerProperties.AckMode.BATCH);
    }

    /** 파티션을 받은 뒤(이후 메시지를 받을 수 있을 때) 다른 파드들에게 접속자 전체를 요청한다. */
    @Override
    public void onPartitionsAssigned(Map<TopicPartition, Long> assignments, ConsumerSeekCallback callback) {
        notifier.requestSync();
    }

    /** 앱이 뜨면 주기 작업을 시작한다. */
    @EventListener(ApplicationReadyEvent.class)
    public void start() {
        syncTask = scheduler.scheduleAtFixedRate(this::tick, SYNC_INTERVAL);
        accessTask = scheduler.scheduleAtFixedRate(this::recheckAccess, accessRecheckInterval);
    }

    /** 이 파드 구독자의 권한을 다시 확인한다. 실패해도 다음 주기에 다시 한다. */
    void recheckAccess() {
        try {
            notifier.recheckAccess();
        } catch (RuntimeException e) {
            log.warn("canvas 구독 권한 재확인 실패: reason={}", e.getClass().getSimpleName());
        }
    }

    /** 자기 접속자 전체를 보내고, 소식이 끊긴 파드를 지운다. 실패해도 다음 주기에 다시 한다. */
    void tick() {
        try {
            notifier.publishSync();
            notifier.expireRemote(System.nanoTime());
        } catch (RuntimeException e) {
            log.warn("canvas 접속자 동기화 실패: reason={}", e.getClass().getSimpleName());
        }
    }

    /** 내려갈 때 주기 작업을 멈추고, 다른 파드가 이 파드의 접속자를 바로 지우게 알린다. */
    @PreDestroy
    public void stop() {
        if (syncTask != null) {
            syncTask.cancel(false);
        }
        if (accessTask != null) {
            accessTask.cancel(false);
        }
        notifier.publishLeaving();
    }
}
