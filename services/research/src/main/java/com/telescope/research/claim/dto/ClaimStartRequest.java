package com.telescope.research.claim.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;

import java.util.List;

/**
 * 주장 만들기 시작 요청(#498). 기준 시점·허용 문서·판은 받지 않고 서버가 정한다.
 *
 * @param canvasId        주장을 만들 캔버스
 * @param selectedCardIds 근거로 쓸 카드. 1~50개, 모두 그 캔버스에 있어야 한다
 * @param userPrompt      세우고 싶은 주장의 방향과 쓸 문서. 앞뒤 공백을 지운 뒤 1~2,000자
 */
public record ClaimStartRequest(
        @NotNull @Positive Long canvasId,
        @NotNull @Size(min = 1, max = ClaimStartRequest.CARDS_MAX) List<@NotBlank String> selectedCardIds,
        @NotBlank @Size(max = ClaimStartRequest.PROMPT_MAX) String userPrompt
) {
    /** 고를 수 있는 카드 수 상한(docs/ai/agent-claim.md 7.2). */
    public static final int CARDS_MAX = 50;
    /** 주장 방향 최대 길이. LLM 입력이 한없이 커지지 않게 한다. */
    public static final int PROMPT_MAX = 2000;
}
