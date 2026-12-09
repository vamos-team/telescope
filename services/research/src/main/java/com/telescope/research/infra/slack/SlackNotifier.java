package com.telescope.research.infra.slack;

import java.util.List;

/** 슬랙 채널로 글을 보낸다. */
public interface SlackNotifier {

    /**
     * 글 하나를 보낸다.
     *
     * @throws RuntimeException 보내지 못했을 때
     */
    void send(SlackMessage message);

    /** 글자만 보낸다. */
    default void send(String text) {
        send(new SlackMessage(text, List.of()));
    }
}
