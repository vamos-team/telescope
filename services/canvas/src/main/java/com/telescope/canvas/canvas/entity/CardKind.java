package com.telescope.canvas.canvas.entity;

import com.fasterxml.jackson.annotation.JsonValue;

import java.util.Locale;

/**
 * 카드 종류. 종류별 필드는 {@code canvas_card.props}(JSONB)에 둔다.
 *
 * <ul>
 *   <li>{@code TABLE}: 공시 표 (tableId, rows, cols, vcol, edits, sort)</li>
 *   <li>{@code COMPARE}: 표 비교 (sources)</li>
 *   <li>{@code DOC}: IR·AR·뉴스·사내 자료 (docId)</li>
 *   <li>{@code MEMO}: 메모 카드. 본문은 {@code text} 컬럼</li>
 *   <li>{@code DASH}: 대시보드 (panel)</li>
 *   <li>{@code CHART}: 시각화 (sources: 원본 표 카드 ID. 비교와 같은 계산을 쓴다)</li>
 *   <li>{@code CLAIM}: 주장 카드(#498) (claimRunId, edited). 주장 문장은 {@code text} 컬럼. 뒷받침·반대 근거는 research에서 읽는다</li>
 * </ul>
 */
public enum CardKind {
    TABLE, COMPARE, DOC, MEMO, DASH, CHART, CLAIM;

    /** API에서 쓰는 소문자 값을 돌려준다. */
    @JsonValue
    public String apiValue() {
        return name().toLowerCase(Locale.ROOT);
    }
}
