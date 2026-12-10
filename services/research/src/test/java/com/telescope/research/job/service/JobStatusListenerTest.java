package com.telescope.research.job.service;

import com.telescope.research.infra.storage.FileStorage;
import com.telescope.research.job.entity.JobStatus;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.core.io.Resource;

import java.nio.charset.StandardCharsets;
import java.time.OffsetDateTime;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

/** 상태 소비자(#795): 봉투·payload 파싱, 성공 시 결과 파일 로드, 상태 매핑. */
class JobStatusListenerTest {

    private final JobService jobService = mock(JobService.class);
    private final FileStorage fileStorage = mock(FileStorage.class);
    private final JobStatusListener listener = new JobStatusListener(jobService, fileStorage);

    private static String envelope(String payload) {
        return "{\"eventId\":\"e1\",\"eventType\":\"job.status\",\"eventVersion\":1,"
                + "\"occurredAt\":\"2026-12-10T00:00:40Z\",\"traceId\":\"t1\",\"payload\":" + payload + "}";
    }

    @Test
    void SUCCEEDED는_결과_파일을_읽어_완료로_반영한다() {
        when(fileStorage.load("job-results/42/a1.json"))
                .thenReturn(resource("{\"summary\":\"요약\"}"));

        listener.onStatus(envelope("{\"jobId\":42,\"attemptId\":\"a1\",\"status\":\"SUCCEEDED\","
                + "\"startedAt\":\"2026-12-10T00:00:10Z\",\"finishedAt\":\"2026-12-10T00:00:40Z\","
                + "\"resultLocation\":\"job-results/42/a1.json\"}"));

        ArgumentCaptor<Object> result = ArgumentCaptor.forClass(Object.class);
        verify(jobService).applyStatusEvent(eq(42L), eq("a1"), eq(JobStatus.SUCCEEDED), eq(null), result.capture(),
                eq(OffsetDateTime.parse("2026-12-10T00:00:10Z")), eq(OffsetDateTime.parse("2026-12-10T00:00:40Z")));
        assertThat(result.getValue()).isEqualTo(Map.of("summary", "요약"));
    }

    @Test
    void FAILED는_사유와_함께_반영하고_파일을_읽지_않는다() {
        listener.onStatus(envelope("{\"jobId\":42,\"attemptId\":\"a1\",\"status\":\"FAILED\","
                + "\"errorMessage\":\"검토 결과를 만들지 못했습니다.\"}"));

        verify(jobService).applyStatusEvent(eq(42L), eq("a1"), eq(JobStatus.FAILED), eq("검토 결과를 만들지 못했습니다."),
                eq(null), any(), any());
        verifyNoInteractions(fileStorage);
    }

    @Test
    void SUCCEEDED인데_결과_위치가_없으면_결과_없이_완료한다() {
        listener.onStatus(envelope("{\"jobId\":42,\"attemptId\":\"a1\",\"status\":\"SUCCEEDED\"}"));

        verify(jobService).applyStatusEvent(eq(42L), eq("a1"), eq(JobStatus.SUCCEEDED), eq(null), eq(null), any(), any());
        verifyNoInteractions(fileStorage);
    }

    @Test
    void 봉투가_JSON이_아니면_건너뛴다() {
        listener.onStatus("not json");

        verifyNoInteractions(jobService, fileStorage);
    }

    @Test
    void 모르는_상태는_건너뛴다() {
        listener.onStatus(envelope("{\"jobId\":42,\"attemptId\":\"a1\",\"status\":\"CANCELLED\"}"));

        verify(jobService, never()).applyStatusEvent(any(), any(), any(), any(), any(), any(), any());
    }

    @Test
    void jobId가_없으면_건너뛴다() {
        listener.onStatus(envelope("{\"attemptId\":\"a1\",\"status\":\"RUNNING\"}"));

        verify(jobService, never()).applyStatusEvent(any(), any(), any(), any(), any(), any(), any());
    }

    private static Resource resource(String json) {
        return new ByteArrayResource(json.getBytes(StandardCharsets.UTF_8));
    }
}
