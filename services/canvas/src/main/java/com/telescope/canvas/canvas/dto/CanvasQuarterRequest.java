package com.telescope.canvas.canvas.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;

/**
 * 캔버스 분기(기준 시점) 변경 요청(#616). 소유자만 보낼 수 있다.
 *
 * @param quarter 새 분기. {@code "YYYY년 N분기"}만 받는다(만들기와 같은 검사, {@link QuarterFormat})
 */
public record CanvasQuarterRequest(
        @NotBlank @Pattern(regexp = QuarterFormat.REGEXP, message = QuarterFormat.MESSAGE) String quarter
) {
}
