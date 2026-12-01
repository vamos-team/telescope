package com.telescope.common.event;

import org.junit.jupiter.api.Test;

import java.time.Instant;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

class EventJsonTest {

    record JobRequested(long jobId, String jobType) {
    }

    @Test
    void 봉투의_필드를_그대로_쓰고_읽는다() {
        EventEnvelope envelope = new EventEnvelope("e-1", "job.requested", 1, Instant.parse("2026-12-01T00:00:00Z"),
                "trace-1", EventJson.valueToTree(new JobRequested(7L, "ANALYSIS")));

        String json = EventJson.write(envelope);
        EventEnvelope read = EventJson.read(json);

        // payload는 숫자 노드 종류(long→int)가 달라질 수 있어 형식을 정해 읽어 비교한다
        assertThat(read).usingRecursiveComparison().ignoringFields("payload").isEqualTo(envelope);
        assertThat(read.payloadAs(JobRequested.class)).isEqualTo(new JobRequested(7L, "ANALYSIS"));
        // 발생 시각은 숫자가 아니라 ISO-8601 문자열로 쓴다(다른 언어의 소비자도 읽기 쉽게)
        assertThat(json).contains("\"occurredAt\":\"2026-12-01T00:00:00Z\"");
    }

    @Test
    void 모르는_필드는_봉투와_내용_모두에서_무시한다() {
        String json = """
                {"eventId":"e-2","eventType":"job.requested","eventVersion":1,"occurredAt":"2026-12-01T00:00:00Z",
                 "traceId":"t","payload":{"jobId":7,"jobType":"ANALYSIS","addedLater":true},"partition":3}""";

        EventEnvelope read = EventJson.read(json);

        assertThat(read.eventId()).isEqualTo("e-2");
        assertThat(read.payloadAs(JobRequested.class)).isEqualTo(new JobRequested(7L, "ANALYSIS"));
    }

    @Test
    void 내용은_객체나_맵_어느_쪽으로든_넣을_수_있다() {
        EventEnvelope envelope = new EventEnvelope("e-3", "x.y", 1, Instant.EPOCH, "t", EventJson.valueToTree(Map.of("a", 1)));

        assertThat(EventJson.read(EventJson.write(envelope)).payload().get("a").asInt()).isEqualTo(1);
    }
}
