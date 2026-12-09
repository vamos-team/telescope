package com.telescope.research.summary.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;

import java.util.List;

/**
 * 정리 시작 요청(#630, docs/ai/agent-summary.md 7.5). 기준 시점·허용 문서·판은 받지 않는다(서버가 캔버스 분기로 정함).
 *
 * @param canvasId        캔버스 번호
 * @param selectedCardIds 근거로 고른 카드 ID. 1~{@value #CARDS_MAX}개, 중복 없이, 모두 캔버스에 있어야 한다
 * @param instruction     정리 방식 지시. 앞뒤 공백을 뺀 뒤 1~{@value #INSTRUCTION_MAX}자(코드 포인트). 범위를 바꾸지 못한다
 *
 * <p>개수·길이·빈 지시는 계약 문구(agent-summary.md 7.4)로 답하려고 서비스가 확인한다. 여기서는 모양만 본다.
 */
public record SummaryStartRequest(
        @NotNull @Positive Long canvasId,
        @NotNull List<@NotBlank String> selectedCardIds,
        @NotNull String instruction
) {
    /** 지시 최대 길이(job-shell과 같음). 앞뒤 공백을 뺀 코드 포인트 수로 서비스가 확인한다. */
    public static final int INSTRUCTION_MAX = 2000;
    /** 한 번에 고를 수 있는 카드 수(job-shell과 같음). */
    public static final int CARDS_MAX = 50;
}
