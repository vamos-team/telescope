package com.telescope.research.analystview.dto;

/**
 * 애널리스트 Agent 시작 응답(#657). 진행 중인 같은 요청이 있으면 그 실행을 돌려준다(analyst-view.md V5).
 *
 * @param jobId         작업 번호. {@code GET /api/v1/jobs/{jobId}}로 진행을 본다
 * @param analystViewId 실행 번호. 결과는 {@code GET /api/v1/analyst-views/{id}}
 */
public record AnalystViewStartResponse(Long jobId, Long analystViewId) {
}
