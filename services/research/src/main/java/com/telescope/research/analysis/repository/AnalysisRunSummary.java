package com.telescope.research.analysis.repository;

import java.time.LocalDate;
import java.time.LocalDateTime;

/**
 * 분석 목록에 필요한 컬럼만 읽은 한 줄. 목록 응답({@code AnalysisSummaryResponse}, api-spec 7.5)의 필드와 1:1이며,
 * 큰 컬럼({@code canvas_snapshot}, {@code result})은 읽지 않는다. 응답 필드를 바꾸면 이 레코드와 조회 쿼리를 함께 고친다
 * (어긋나면 기동 때 쿼리 검사에서 실패한다).
 */
public record AnalysisRunSummary(
        Long id,
        Long jobId,
        LocalDate asOfDate,
        String userInput,
        Long requestedBy,
        Long canvasLastSeq,
        LocalDateTime createdAt
) {
}
