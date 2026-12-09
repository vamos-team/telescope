package com.telescope.research.datasync.event;

/**
 * 새 재무 데이터 판이 활성화됐다(#669). 적재 결과를 저장한 트랜잭션이 커밋된 뒤 듣는 쪽이 처리한다. 판에 기대는 결과를 미리
 * 만드는 일(둘러보기 연간 애널리스트 Agent)이 적재 코드에 직접 묶이지 않게 이벤트로 알린다.
 *
 * @param dataVersionId 새로 활성화된 판
 */
public record DataVersionActivated(Long dataVersionId) {
}
