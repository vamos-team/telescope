package com.telescope.research.job.service;

import com.telescope.research.job.entity.JobType;

/**
 * 끝난 작업의 결과를 대상 도메인(자료 준비, 분석, 예측)에 저장하는 연결 지점.
 *
 * <p>대상 도메인이 자기 작업 종류에 맞게 구현해 빈으로 등록한다. job 도메인은 대상 도메인을 직접 알지 않고
 * 이 인터페이스로만 부른다. 작업 종류마다 처리기는 하나만 둔다(둘이면 기동 시점에 실패한다).
 *
 * <p>{@link JobService}는 ai가 {@code SUCCEEDED}를 알려 줄 때 작업 행을 잠근 트랜잭션 안에서 이 처리기를 부르고,
 * 같은 트랜잭션에서 작업을 완료로 확정한다. 그래서 구현은 다음을 지켜야 한다.
 * <ul>
 *   <li>DB 저장만 한다. 외부 호출(ai 서비스, 파일 저장소)을 하지 않는다. 트랜잭션과 행 잠금이 길어진다.</li>
 *   <li>저장하지 못하면 예외를 던진다. 저장과 완료 확정이 함께 되돌려지고, 다음 조회에서 다시 시도한다.</li>
 *   <li>같은 작업의 결과가 두 번 들어오지 않는다고 기대해도 된다(행 잠금 후 이미 끝났으면 부르지 않는다).</li>
 * </ul>
 *
 * <p>저장 전에 외부 호출이 꼭 필요하면 {@link #prepareResult}에서 한다(#759). 이 단계는 트랜잭션·행 잠금 <b>밖</b>에서
 * 먼저 돌고, 돌려준 값이 {@link #saveResult}로 들어간다.
 */
public interface JobResultHandler {

    /** 이 처리기가 맡는 작업 종류. */
    JobType jobType();

    /**
     * 작업 결과를 대상 도메인에 저장한다.
     *
     * @param jobId  backend의 작업 ID. 대상(예: {@code DocumentVersion.jobId})을 찾는 데 쓴다
     * @param result ai가 돌려준 결과(JSON을 읽은 값). 모양은 작업 종류마다 다르며 비어 있을 수 있다
     * @throws RuntimeException 저장하지 못했을 때. 작업은 끝나지 않고 다시 시도된다
     */
    void saveResult(Long jobId, Object result);

    /**
     * 저장 전 준비(#759). 트랜잭션·행 잠금 밖에서 {@link #saveResult}보다 먼저 부른다. 외부 호출이 필요한 처리(예: 카드 구성
     * 결과의 네이버 기사를 ingestion-worker에 고르기로 저장)를 여기서 하고, 그 결과를 반영한 값을 돌려준다.
     *
     * <p>잠금 밖이라 같은 결과로 두 번 불릴 수 있다(두 조회가 겹칠 때). 같은 입력에 같은 결과를 내고, 두 번 해도 해가 없어야
     * 한다. 기본은 아무것도 하지 않는다.
     *
     * @return {@link #saveResult}에 넘길 결과
     * @throws RuntimeException 준비하지 못했을 때. 저장 실패와 같이 다음 조회에서 다시 시도한다
     */
    default Object prepareResult(Long jobId, Object result) {
        return result;
    }
}
