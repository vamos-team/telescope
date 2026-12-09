package com.telescope.research.infra.slack;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

import java.time.Duration;

/**
 * 슬랙 알림 설정({@code infra.slack}).
 *
 * @param webhookUrl     슬랙 웹훅 주소. 비어 있으면 알림을 보내지 않는다. 설정 파일에 값을 넣지 않는다
 * @param connectTimeout 연결 제한 시간
 * @param readTimeout    응답 제한 시간
 */
@ConfigurationProperties(prefix = "infra.slack")
public record SlackProperties(
        String webhookUrl,
        @DefaultValue("2s") Duration connectTimeout,
        @DefaultValue("5s") Duration readTimeout
) {
}
