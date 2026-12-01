package com.telescope.research.analysis.dto;

import com.telescope.research.job.entity.JobStatus;

import java.util.List;

/**
 * 분석의 가장 최근 질문 생성 실행(진행 상태 표시용). 결과 본문은 {@link AnalysisResponse#questions()}에 따로 싣는다.
 *
 * @param id               질문 생성 실행 번호
 * @param jobId            진행 상태를 폴링할 작업 번호
 * @param status           작업 상태
 * @param errorMessage     실패 사유. 실패가 아니면 {@code null}
 * @param droppedCiteCount research가 근거 확인으로 뺀 근거·질문·가정 수. 끝나기 전이면 {@code null}
 * @param warnings         ai 경고({@code meta.warnings}). 없으면 빈 목록
 */
public record QuestionRunView(
        Long id,
        Long jobId,
        JobStatus status,
        String errorMessage,
        Integer droppedCiteCount,
        List<String> warnings
) {
}
