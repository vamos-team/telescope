package com.telescope.research.analystview.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;

import java.util.List;
import java.util.Set;

/**
 * 애널리스트 Agent 시작 요청(#657, api-spec.md 7.10). 기준 시점·허용 문서·판은 받지 않는다(서버가 캔버스 분기로 정함).
 *
 * @param canvasId        캔버스 번호
 * @param selectedCardIds 고른 카드 ID. 1~{@value #CARDS_MAX}개, 중복 없이, 모두 캔버스에 있어야 한다. IR 또는 뉴스 카드가 있어야 한다
 * @param company         대상 회사({@link #COMPANIES} 중 하나). 예측모델이 한 회사만 받는다
 *
 * <p>개수·중복·회사는 계약 문구(api-spec.md 7.10)로 답하려고 서비스가 확인한다. 여기서는 모양만 본다(정리와 같은 이유).
 */
public record AnalystViewStartRequest(
        @NotNull @Positive Long canvasId,
        @NotNull List<@NotBlank String> selectedCardIds,
        @NotNull String company
) {
    /** 한 번에 고를 수 있는 카드 수(job-shell과 같음). */
    public static final int CARDS_MAX = 50;
    /** 대상 회사(통신 3사, job-shell과 같음). */
    public static final Set<String> COMPANIES = Set.of("SKT", "KT", "LGU+");
}
