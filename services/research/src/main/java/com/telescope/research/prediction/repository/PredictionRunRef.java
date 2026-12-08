package com.telescope.research.prediction.repository;

/**
 * 질문 생성·평가 실행의 번호와 작업 번호만 읽은 한 줄. 진행 중·최근 성공한 실행을 고를 때 결과 JSON을 읽지 않으려고 쓴다.
 */
public record PredictionRunRef(Long id, Long jobId) {
}
