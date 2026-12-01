package com.telescope.research.analysis.dto;

import com.telescope.research.job.entity.JobStatus;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;

/**
 * 질문 생성(#219)이 바탕으로 쓰는 분석 실행(분석 기능이 질문 기능에 넘기는 값). 권한 확인은 하지 않은 값이다.
 *
 * @param id                 분석 실행 번호
 * @param canvasId           분석한 캔버스. 질문 생성 권한을 이 캔버스로 확인한다
 * @param status             분석 작업 상태
 * @param asOfDate           기준 시점. 질문 생성도 같은 값을 쓴다
 * @param dataVersionId      분석에 쓴 재무 데이터 판. 없으면 {@code null}
 * @param documentVersionIds 분석에 허용한 문서 버전
 * @param review             근거 확인을 거친 검토 결과. 아직 없으면 {@code null}
 */
public record AnalysisSource(
        Long id,
        Long canvasId,
        JobStatus status,
        LocalDate asOfDate,
        Long dataVersionId,
        List<Long> documentVersionIds,
        Map<String, Object> review
) {
}
