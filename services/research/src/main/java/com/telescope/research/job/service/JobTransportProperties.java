package com.telescope.research.job.service;

import com.telescope.research.job.entity.JobTransport;
import com.telescope.research.job.entity.JobType;
import org.springframework.boot.context.properties.ConfigurationProperties;

import java.util.Map;

/**
 * 작업 종류별 전송 방식(#214, {@code app.job.transport.<종류>}). 키는 작업 종류(예: {@code card-plan}), 값은
 * {@code http}·{@code kafka}다. 적지 않은 종류는 {@code http}다.
 */
@ConfigurationProperties(prefix = "app.job")
public record JobTransportProperties(Map<JobType, JobTransport> transport) {

    public JobTransportProperties {
        transport = transport == null ? Map.of() : Map.copyOf(transport);
    }

    /** 이 종류의 전송 방식. 설정이 없으면 HTTP. */
    public JobTransport of(JobType jobType) {
        return transport.getOrDefault(jobType, JobTransport.HTTP);
    }

    /** Kafka로 보내는 종류가 하나라도 있는지. */
    public boolean anyKafka() {
        return transport.containsValue(JobTransport.KAFKA);
    }
}
