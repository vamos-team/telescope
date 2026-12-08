package com.telescope.canvas.canvas.dto;

/**
 * 캔버스 분기 형식. 만들기({@link CanvasCreateRequest})와 바꾸기({@link CanvasQuarterRequest})가 같은 검사를 쓰게 한곳에 둔다.
 * research는 이 형식만 읽어 분기 말일을 기준 시점으로 계산한다({@code AsOfDate}, canvas.md 12장 S4).
 */
public final class QuarterFormat {

    /** {@code "2026년 1분기"}. */
    public static final String REGEXP = "\\d{4}년 [1-4]분기";

    /** 형식이 다를 때 {@code C001} 메시지. */
    public static final String MESSAGE = "\"2026년 1분기\" 형식이어야 합니다";

    private QuarterFormat() {
    }
}
