package com.telescope.research.infra.retrieval;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

import java.time.Duration;

@ConfigurationProperties(prefix = "infra.retrieval-client")
public record RetrievalClientProperties(
        @DefaultValue("disabled") String mode, String baseUrl, String apiKey,
        @DefaultValue("2s") Duration connectTimeout, @DefaultValue("60s") Duration readTimeout,
        @DefaultValue("50") int maxConcurrent, @DefaultValue("2s") Duration maxWait
) {
    public RetrievalClientProperties {
        if (!"http".equals(mode) && !"disabled".equals(mode)) {
            throw new IllegalArgumentException("retrieval mode는 http 또는 disabled여야 합니다.");
        }
        if (connectTimeout == null || connectTimeout.isZero() || connectTimeout.isNegative()
                || readTimeout == null || readTimeout.isZero() || readTimeout.isNegative()) {
            throw new IllegalArgumentException("retrieval timeout은 양수여야 합니다.");
        }
        if (maxConcurrent < 1 || maxWait == null || maxWait.isNegative()) {
            throw new IllegalArgumentException("retrieval 동시 요청 수는 1 이상, 대기 시간은 0 이상이어야 합니다.");
        }
    }

    @Override
    public String toString() {
        return "RetrievalClientProperties[mode=" + mode + ", apiKey=****, connectTimeout=" + connectTimeout
                + ", readTimeout=" + readTimeout + ", maxConcurrent=" + maxConcurrent + ", maxWait=" + maxWait + "]";
    }
}
