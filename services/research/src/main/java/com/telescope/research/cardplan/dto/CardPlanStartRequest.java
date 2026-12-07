package com.telescope.research.cardplan.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;

/**
 * 프롬프트 카드 구성 시작 요청(#527, docs/backend/card-plan.md 4장). 기준 시점은 받지 않는다(서버가 캔버스 분기로 정함, P1).
 *
 * @param canvasId 캔버스 번호
 * @param prompt   입력창의 문장. 앞뒤 공백을 뺀 뒤 1~{@value #PROMPT_MAX}자
 */
public record CardPlanStartRequest(
        @NotNull @Positive Long canvasId,
        @NotBlank @Size(max = CardPlanStartRequest.PROMPT_MAX) String prompt
) {
    /** 문장 최대 길이(card-plan.md 4장, job-shell과 같음). */
    public static final int PROMPT_MAX = 500;
}
