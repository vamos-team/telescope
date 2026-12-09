package com.telescope.research.infra.slack;

import org.springframework.web.client.RestClient;

import java.util.LinkedHashMap;
import java.util.Map;

/** 슬랙 웹훅으로 글을 보낸다. 주소가 비밀 값이라 예외 메시지를 그대로 올리지 않는다. */
public class SlackNotifierHttp implements SlackNotifier {

    private final RestClient client;
    private final String webhookUrl;

    public SlackNotifierHttp(RestClient client, String webhookUrl) {
        this.client = client;
        this.webhookUrl = webhookUrl;
    }

    @Override
    public void send(SlackMessage message) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("text", message.text());
        if (!message.blocks().isEmpty()) {
            body.put("blocks", message.blocks());
        }
        try {
            client.post().uri(webhookUrl).body(body).retrieve().toBodilessEntity();
        } catch (RuntimeException e) {
            throw new IllegalStateException("슬랙 전송 실패: " + e.getClass().getSimpleName());
        }
    }
}
