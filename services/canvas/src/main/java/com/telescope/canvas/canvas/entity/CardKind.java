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
 *   <li>{@code SUMMARY}: AI 정리 카드(#630) (summaryRunId, text: 첫 주장). 주장 목록·본문·근거는 research 정리 실행에서 읽는다.
 *       AI가 쓴 글이라 메모 카드의 {@code text} 컬럼이 아니라 {@code props}에 둔다</li>
 *   <li>{@code ANALYST_VIEW}: 애널리스트 의견 카드(#657) (analystViewRunId, text: 요약 제목). 투자의견·요약·근거는 research
 *       애널리스트 의견 실행에서 읽는다. 정리 카드와 같은 이유로 글을 {@code props}에 둔다</li>
 *   <li>{@code STAMP}: 도장(#763) (stamp: 도장 종류 10종 중 하나). 찍은 사람은 {@code createdBy}이고, 색·캐릭터는 화면이
 *       찍은 사람으로 정한다. 반응 표시라 분석 입력·카드 수에 넣지 않는다</li>
 * </ul>
 */
public enum CardKind {
    TABLE, COMPARE, DOC, MEMO, DASH, CHART, SUMMARY, ANALYST_VIEW, STAMP;

    /** API에서 쓰는 소문자 값을 돌려준다. */
    @JsonValue
    public String apiValue() {
        return name().toLowerCase(Locale.ROOT);
    }
}
