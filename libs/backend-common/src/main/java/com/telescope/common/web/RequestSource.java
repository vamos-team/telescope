package com.telescope.common.web;

import java.util.Locale;
import java.util.Set;

/**
 * 요청을 보낸 곳(#561): 브라우저({@value #WEB})인지 stela(telescope-cli) 에이전트({@value #STELA})인지.
 * canvas(카드·이벤트·캔버스 만든 곳)와 research(정리 실행을 시작한 곳, #630)가 같은 규칙으로 읽는다.
 *
 * <p>보내는 쪽이 적는 값이라 <b>표시용</b>이다. 권한을 나누는 데 쓰지 않는다. 화면에 그대로 보이므로 정해 둔 값만 받고,
 * 모르는 값·빈 값은 {@value #WEB}로 둔다. 규약은 {@code docs/backend/api-spec.md} 5.2, 결정은 {@code canvas.md} D29.
 */
public final class RequestSource {

    /** 출처를 밝히는 요청 헤더. 값은 {@value #WEB} 또는 {@value #STELA}. */
    public static final String HEADER = "X-Client-Source";
    public static final String WEB = "web";
    public static final String STELA = "stela";

    private static final Set<String> KNOWN = Set.of(WEB, STELA);
    /** stela가 모든 요청에 보내는 User-Agent 머리(예: {@code stela/0.3.1}). */
    private static final String STELA_AGENT = "stela/";

    private RequestSource() {
    }

    /**
     * 요청의 출처를 정한다. 헤더가 있으면 그 값(정해 둔 값만), 없으면 User-Agent가 {@code stela/}로 시작할 때 {@value #STELA},
     * 그 밖은 {@value #WEB}.
     *
     * @param header    {@value #HEADER} 값. 없을 수 있다
     * @param userAgent {@code User-Agent} 값. 없을 수 있다
     */
    public static String resolve(String header, String userAgent) {
        if (header != null && !header.isBlank()) {
            String value = header.strip().toLowerCase(Locale.ROOT);
            return KNOWN.contains(value) ? value : WEB;
        }
        if (userAgent != null && userAgent.strip().toLowerCase(Locale.ROOT).startsWith(STELA_AGENT)) {
            return STELA;
        }
        return WEB;
    }
}
