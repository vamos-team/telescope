package com.telescope.research.job.service;

import com.telescope.common.event.ConditionalOnKafka;
import com.telescope.common.event.EventJson;
import com.telescope.research.infra.storage.FileStorage;
import com.telescope.research.job.dto.JobStatusEvent;
import com.telescope.research.job.entity.JobStatus;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.stereotype.Component;
import tools.jackson.databind.DeserializationFeature;
import tools.jackson.databind.json.JsonMapper;

import java.nio.charset.StandardCharsets;

/**
 * job-shell이 상태 토픽({@code telescope.job.status})에 올린 작업 상태를 받아 {@code job} 표에 반영한다(#795, #214).
 * Kafka 주소가 있을 때만 켜진다.
 *
 * <ul>
 *   <li>컨슈머 그룹은 파드 사이에 공유한다(한 상태 이벤트를 파드 하나만 처리). 지난 메시지도 읽어 재배포에도 상태가 남는다.</li>
 *   <li>{@code SUCCEEDED}는 본문 대신 결과 파일 키({@code resultLocation})가 온다. 파일을 읽어 폴링 경로와 같은
 *       결과 처리기로 저장하고 완료로 바꾼다. {@code RUNNING}·{@code FAILED}는 상태만 반영한다.</li>
 *   <li>처리에 실패하면(파일 읽기·결과 저장) 예외를 던져 오프셋을 커밋하지 않고 다시 받게 한다(최소 한 번 처리).
 *       봉투·payload가 규약에 맞지 않거나 모르는 상태면 다시 받아도 같으므로 기록만 남기고 넘어간다.</li>
 *   <li>이미 끝난 작업에 다시 와도 {@link JobService#applyStatusEvent}가 그대로 둔다(멱등).</li>
 * </ul>
 */
@Slf4j
@Component
@ConditionalOnKafka
@RequiredArgsConstructor
public class JobStatusListener {

    /** 상태 토픽 이름. job-shell {@code job_shell.kafka.topics.STATUS_TOPIC}과 같아야 한다. */
    public static final String STATUS_TOPIC = "telescope.job.status";
    static final String GROUP_ID = "research-job-status";

    private static final JsonMapper RESULT_MAPPER = JsonMapper.builder()
            .disable(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES)
            .build();

    private final JobService jobService;
    private final FileStorage fileStorage;

    /** 상태 이벤트 하나를 처리한다. 실패 시 던지는 예외는 오프셋 커밋을 막아 다시 받게 한다. */
    @KafkaListener(id = GROUP_ID, topics = STATUS_TOPIC, groupId = GROUP_ID)
    public void onStatus(String value) {
        JobStatusEvent event;
        try {
            event = EventJson.read(value).payloadAs(JobStatusEvent.class);
        } catch (RuntimeException e) {
            // 규약에 맞지 않는 메시지. 다시 받아도 같으므로 넘어간다(내용은 로그에 남기지 않는다).
            log.warn("작업 상태 이벤트를 읽지 못해 건너뛴다: reason={}", e.getClass().getSimpleName());
            return;
        }
        JobStatus status = toStatus(event.status());
        if (event.jobId() == null || status == null) {
            log.warn("작업 상태 이벤트에 jobId 또는 status가 없어 건너뛴다: jobId={}, status={}", event.jobId(), event.status());
            return;
        }

        Object result = status == JobStatus.SUCCEEDED ? loadResult(event.jobId(), event.resultLocation()) : null;
        jobService.applyStatusEvent(event.jobId(), status, event.errorMessage(), result,
                event.startedAt(), event.finishedAt());
    }

    /** 결과 파일을 읽어 본문으로 바꾼다. 읽지 못하면 예외를 던져 다시 받게 한다. */
    private Object loadResult(Long jobId, String resultLocation) {
        if (resultLocation == null || resultLocation.isBlank()) {
            // 성공인데 결과 위치가 없다. 다시 받아도 같으므로 결과 없이 완료한다(처리기 없는 작업과 같은 취급).
            log.warn("성공 상태인데 결과 위치가 없어 결과 없이 완료한다: jobId={}", jobId);
            return null;
        }
        String json = readString(resultLocation);
        return RESULT_MAPPER.readValue(json, Object.class);
    }

    private String readString(String key) {
        try {
            return fileStorage.load(key).getContentAsString(StandardCharsets.UTF_8);
        } catch (java.io.IOException e) {
            throw new java.io.UncheckedIOException(e);
        }
    }

    private static JobStatus toStatus(String status) {
        if (status == null) {
            return null;
        }
        return switch (status) {
            case "RUNNING" -> JobStatus.RUNNING;
            case "SUCCEEDED" -> JobStatus.SUCCEEDED;
            case "FAILED" -> JobStatus.FAILED;
            default -> null;
        };
    }
}
