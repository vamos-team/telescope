package com.telescope.research.analysis.dto;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;

/**
 * 분석(검토) 시작 요청. 기준 시점은 받지 않고 서버가 캔버스 분기로 계산한다(C2).
 *
 * @param canvasId  분석할 캔버스
 * @param userInput 이번 실행에만 쓰는 검토 기준(선택, C3)
 */
public record AnalysisStartRequest(
        @NotNull @Positive Long canvasId,
        @Size(max = AnalysisStartRequest.USER_INPUT_MAX) String userInput
) {
    /** 검토 기준 최대 길이. LLM 입력이 한없이 커지지 않게 한다(analysis.md A15). */
    public static final int USER_INPUT_MAX = 2000;
}
