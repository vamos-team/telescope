package com.telescope.research.datasync.dto;

/**
 * 관리자 적재 시작 요청(#487). 본문이 없으면 {@code force}는 false다.
 *
 * @param force 바뀌지 않은 단계도 건너뛰지 않고 전체를 다시 만들지. 적재기를 고친 뒤 판을 새로 만들 때 쓴다
 */
public record DataSyncStartRequest(Boolean force) {

    /** 다시 만들기를 요청했는지. 값이 없으면 false다. */
    public boolean forceRebuild() {
        return Boolean.TRUE.equals(force);
    }
}
