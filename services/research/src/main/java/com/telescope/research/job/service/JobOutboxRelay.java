package com.telescope.research.job.service;

import com.telescope.common.event.ConditionalOnKafka;
import com.telescope.common.event.EventPublisher;
import com.telescope.research.job.entity.JobOutbox;
import com.telescope.research.job.repository.JobOutboxRepository;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.domain.PageRequest;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import java.time.Clock;
import java.time.Duration;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

/**
 * 아웃박스의 보내지 않은 요청을 Kafka 요청 토픽으로 발행한다(#214, {@code docs/backend/job-queue.md} Q3).
 * Kafka 주소가 있을 때만 켜진다.
 *
 * <p>한 주기에 한 트랜잭션에서 보내지 않은 행을 {@code batch-size}개까지 잠그고({@code SKIP LOCKED}) 모두 보낸 뒤,
 * 브로커가 받았다고 확인한({@code acks=all}) 행만 보낸 시각을 적는다. research 파드가 여러 대여도 같은 행을 둘이 동시에 보내지 않는다.
 * <ul>
 *   <li>확인을 받지 못했으면(브로커 장애·시간 초과) 실패 횟수만 올리고 다음 주기에 다시 보낸다.</li>
 *   <li>보낸 뒤 시각을 적기 전에 죽거나, 시간 초과 뒤에 실제로는 브로커가 받았으면 같은 요청이 두 번 나간다.
 *       받는 쪽이 작업 번호(키)로 거른다(Q6). 잃는 것보다 두 번 보내는 쪽을 택했다.</li>
 *   <li>보내는 동안 잠근 행은 아웃박스 행뿐이다. 작업({@code job}) 행은 잠그지 않아 화면 조회·상태 갱신을 막지 않는다.
 *       기다리는 시간은 {@code send-timeout}으로, 발행이 메타데이터를 기다리는 시간은 프로듀서 {@code max.block.ms}로 묶는다.</li>
 * </ul>
 * 설정에서 Kafka로 보내는 종류가 없어도 돈다. 설정을 HTTP로 되돌리기 전에 쌓인 행도 원래 토픽으로 보내야 해서다.
 * 보내지 않은 행이 없으면 부분 색인을 읽는 조회 한 번으로 끝난다.
 */
@Slf4j
@Component
@ConditionalOnKafka
public class JobOutboxRelay {

    /** 요청 메시지의 이벤트 종류. 토픽이 작업 종류를 가르므로 하나로 둔다. */
    static final String EVENT_TYPE = "job.requested";
    /** payload(ai 시작 요청 본문) 모양의 버전. */
    static final int EVENT_VERSION = 1;

    private static final JsonMapper MAPPER = JsonMapper.builder().build();

    private final JobOutboxRepository outboxRepository;
    private final EventPublisher publisher;
    private final TransactionTemplate tx;
    private final Clock clock;
    private final int batchSize;
    private final Duration sendTimeout;

    /**
     * @param batchSize   한 주기에 보내는 행 수(1 이상, {@code app.job.outbox.batch-size})
     * @param sendTimeout 한 주기에서 브로커 확인을 기다리는 시간(0보다 큼, {@code app.job.outbox.send-timeout})
     */
    public JobOutboxRelay(JobOutboxRepository outboxRepository, EventPublisher publisher, TransactionTemplate tx, Clock clock,
                          @Value("${app.job.outbox.batch-size:20}") int batchSize,
                          @Value("${app.job.outbox.send-timeout:PT10S}") Duration sendTimeout) {
        if (batchSize < 1) {
            throw new IllegalArgumentException("app.job.outbox.batch-size는 1 이상이어야 합니다: " + batchSize);
        }
        if (sendTimeout.isNegative() || sendTimeout.isZero()) {
            throw new IllegalArgumentException("app.job.outbox.send-timeout은 0보다 커야 합니다: " + sendTimeout);
        }
        this.outboxRepository = outboxRepository;
        this.publisher = publisher;
        this.tx = tx;
        this.clock = clock;
        this.batchSize = batchSize;
        this.sendTimeout = sendTimeout;
    }

    /** 주기마다 한 번 보낸다. 예외는 로그로만 남긴다. 스케줄러 스레드로 올리면 그 회차가 조용히 사라진다. */
    @Scheduled(fixedDelayString = "${app.job.outbox.relay-interval:PT1S}", initialDelayString = "${app.job.outbox.relay-interval:PT1S}")
    public void relayScheduled() {
        try {
            relayOnce();
        } catch (RuntimeException e) {
            log.error("작업 요청 아웃박스 발행 실패", e);
        }
    }

    /**
     * 보내지 않은 행을 한 번 보낸다.
     *
     * @return 이번에 보낸(브로커 확인을 받은) 행 수
     */
    public int relayOnce() {
        return Objects.requireNonNull(tx.execute(status -> {
            List<JobOutbox> rows = outboxRepository.findUnsentForUpdate(PageRequest.of(0, batchSize));
            if (rows.isEmpty()) {
                return 0;
            }
            // 한 행씩 기다리지 않고 모두 보낸 뒤 확인을 모은다. 브로커가 느려도 기다리는 시간이 행 수만큼 늘지 않는다
            List<CompletableFuture<?>> pending = new ArrayList<>(rows.size());
            for (JobOutbox row : rows) {
                pending.add(publish(row));
            }
            long deadline = System.nanoTime() + sendTimeout.toNanos();
            int sent = 0;
            for (int i = 0; i < rows.size(); i++) {
                JobOutbox row = rows.get(i);
                Throwable failure = await(pending.get(i), deadline);
                if (failure == null) {
                    row.markSent(now());
                    sent++;
                } else {
                    row.recordPublishFailure();
                    log.warn("작업 요청 발행 실패, 다음 주기에 다시 보냄: jobId={}, topic={}, failures={}, reason={}",
                            row.getJobId(), row.getTopic(), row.getPublishFailures(), failure.getClass().getSimpleName());
                }
            }
            return sent;
        }));
    }

    /** 한 행을 보낸다. 보내기 전에 실패하면(봉투 규약 위반·프로듀서 오류) 실패한 결과로 돌려준다. */
    private CompletableFuture<?> publish(JobOutbox row) {
        try {
            JsonNode payload = MAPPER.readTree(row.getPayload());
            return publisher.publish(row.getTopic(), String.valueOf(row.getJobId()), EVENT_TYPE, EVENT_VERSION, payload);
        } catch (RuntimeException e) {
            return CompletableFuture.failedFuture(e);
        }
    }

    /** 마감까지 확인을 기다린다. 받았으면 {@code null}, 아니면 실패 원인. */
    private static Throwable await(CompletableFuture<?> future, long deadlineNanos) {
        try {
            future.get(Math.max(0, deadlineNanos - System.nanoTime()), TimeUnit.NANOSECONDS);
            return null;
        } catch (ExecutionException e) {
            return e.getCause() != null ? e.getCause() : e;
        } catch (TimeoutException e) {
            return e;
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return e;
        }
    }

    private LocalDateTime now() {
        return LocalDateTime.now(clock);
    }
}
