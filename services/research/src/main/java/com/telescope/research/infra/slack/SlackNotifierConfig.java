package com.telescope.research.infra.slack;

import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.util.StringUtils;
import org.springframework.web.client.RestClient;

import java.net.http.HttpClient;

/** 웹훅 주소가 있으면 슬랙으로 보내고, 없으면 아무것도 보내지 않는 구현을 등록한다. */
@Configuration
@EnableConfigurationProperties(SlackProperties.class)
public class SlackNotifierConfig {

    @Bean
    SlackNotifier slackNotifier(SlackProperties properties) {
        if (!StringUtils.hasText(properties.webhookUrl())) {
            return message -> { };
        }
        HttpClient httpClient = HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(properties.connectTimeout())
                .build();
        JdkClientHttpRequestFactory requestFactory = new JdkClientHttpRequestFactory(httpClient);
        requestFactory.setReadTimeout(properties.readTimeout());
        return new SlackNotifierHttp(RestClient.builder().requestFactory(requestFactory).build(), properties.webhookUrl());
    }
}
