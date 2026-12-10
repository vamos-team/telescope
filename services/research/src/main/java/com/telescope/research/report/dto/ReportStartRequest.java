package com.telescope.research.report.dto;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;

import java.util.List;

/**
 * 보고서 생성 시작 요청(#830, api-spec.md 7.12). 묶음 수(1~5)와 묶음 일치는 서비스가 확인해 화면 문구로 알린다.
 *
 * @param canvasId 캔버스. 편집 권한이 있어야 한다
 * @param bundles  만들 묶음. 요청 차례가 {@code bundleIndex}가 된다
 */
public record ReportStartRequest(@NotNull Long canvasId, @NotNull List<@Valid @NotNull BundleRef> bundles) {

    /** 만들 묶음 수 상한. */
    public static final int BUNDLES_MAX = 5;

    /**
     * 묶음 하나.
     *
     * @param cardIds 그 묶음의 카드 ID 전부(차례 무관)
     */
    public record BundleRef(@NotEmpty List<@NotBlank String> cardIds) {
    }
}
