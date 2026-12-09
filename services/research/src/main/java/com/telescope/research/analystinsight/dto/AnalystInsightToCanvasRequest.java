package com.telescope.research.analystinsight.dto;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;

import java.util.List;

/**
 * 둘러보기 연간 애널리스트 Agent 결과를 캔버스로 옮기는 요청(#679, api-spec.md 7.11).
 *
 * @param canvasId 옮길 캔버스
 * @param cards    함께 놓을 근거 표 카드(화면이 만든 카드 ID와 표·행·열). 결과의 근거 표 셀({@code evidenceTables}) 안이어야
 *                 한다. 0~{@value #CARDS_MAX}장
 */
public record AnalystInsightToCanvasRequest(
        @NotNull @Positive Long canvasId,
        @NotNull List<@Valid @NotNull TableCard> cards
) {
    /** 한 번에 놓을 수 있는 표 카드 수(애널리스트 Agent 고른 카드 상한과 같음). */
    public static final int CARDS_MAX = 50;

    /**
     * 놓을 표 카드 한 장. 화면이 같은 묶음의 {@code add_card}로 이 값 그대로 놓는다.
     *
     * @param id      카드 ID(UUID, 화면이 만든 값)
     * @param tableId 공시 표 ID({@code 접수번호:표코드})
     * @param rows    고른 행
     * @param cols    고른 열
     */
    public record TableCard(@NotBlank String id, @NotBlank String tableId, @NotNull List<Integer> rows,
                            @NotNull List<Integer> cols) {
    }
}
