package com.telescope.research.infra.slack;

import java.util.List;
import java.util.Map;

/**
 * 슬랙으로 보낼 글.
 *
 * @param text   알림 미리보기와 접근성용 글. 블록이 있어도 항상 채운다
 * @param blocks Block Kit 블록. 비어 있으면 {@code text}만 보낸다
 */
public record SlackMessage(String text, List<Map<String, Object>> blocks) {

    public SlackMessage {
        blocks = blocks == null ? List.of() : List.copyOf(blocks);
    }
}
