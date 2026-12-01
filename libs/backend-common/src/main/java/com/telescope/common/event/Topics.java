package com.telescope.common.event;

import java.util.regex.Pattern;

/**
 * 토픽 이름 규약: {@code telescope.<도메인>.<이벤트>}(예: {@code telescope.job.requested}).
 * 도메인과 이벤트는 영문 소문자로 시작하고 소문자·숫자·하이픈만 쓴다.
 */
public final class Topics {

    public static final String PREFIX = "telescope";
    private static final Pattern SEGMENT = Pattern.compile("[a-z][a-z0-9-]*");

    private Topics() {
    }

    /**
     * 도메인과 이벤트로 토픽 이름을 만든다.
     *
     * @throws IllegalArgumentException 도메인·이벤트가 비었거나 규약에 맞지 않을 때
     */
    public static String of(String domain, String event) {
        // 문자열 연결은 null을 "null"로 바꿔 규약 검사를 통과시키므로 먼저 막는다
        if (domain == null || event == null) {
            throw new IllegalArgumentException("토픽의 도메인과 이벤트는 비어 있을 수 없습니다: domain=" + domain + ", event=" + event);
        }
        String topic = PREFIX + "." + domain + "." + event;
        if (!isValid(topic)) {
            throw new IllegalArgumentException("토픽 이름은 telescope.<도메인>.<이벤트> 규약을 따라야 합니다: " + topic);
        }
        return topic;
    }

    /** 이름이 규약에 맞는지. */
    public static boolean isValid(String topic) {
        if (topic == null) {
            return false;
        }
        String[] parts = topic.split("\\.", -1);
        return parts.length == 3 && PREFIX.equals(parts[0])
                && SEGMENT.matcher(parts[1]).matches() && SEGMENT.matcher(parts[2]).matches();
    }
}
