package com.telescope.research.infra.retrieval;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

import java.time.Duration;

@ConfigurationProperties(prefix = "infra.retrieval-client")
public record RetrievalClientProperties(
        @DefaultValue("disabled") String mode, String baseUrl, String apiKey,
        @DefaultValue("2s") Duration connectTimeout, @DefaultValue("60s") Duration readTimeout
) {
    public RetrievalClientProperties {
        if (!"http".equals(mode) && !"disabled".equals(mode)) {
            throw new IllegalArgumentException("retrieval mode는 http 또는 disabled여야 합니다.");
        }
        if (connectTimeout == null || connectTimeout.isZero() || connectTimeout.isNegative()
                || readTimeout == null || readTimeout.isZero() || readTimeout.isNegative()) {
            throw new IllegalArgumentException("retrieval timeout은 양수여야 합니다.");
        }
    }

    @Override
    public String toString() {
        return "RetrievalClientProperties[mode=" + mode + ", apiKey=****, connectTimeout=" + connectTimeout
                + ", readTimeout=" + readTimeout + "]";
    }
}
