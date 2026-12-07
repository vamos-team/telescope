package com.telescope.auth.user.entity;

/**
 * 회원 상태(#228, #515). {@link #APPROVED}만 로그인할 수 있다.
 *
 * <p>거절·강퇴는 행을 지우지 않고 상태만 바꾼다. 캔버스·메모 등이 사용자 숫자 ID로 작성자를 가리키므로 이름이 남아야 한다.
 * 거절·강퇴된 사번으로 다시 가입하면 같은 행이 {@link #PENDING}으로 돌아간다.
 */
public enum UserStatus {
    /** 가입하고 관리자 승인을 기다리는 중. */
    PENDING,
    /** 승인됨. 서비스를 쓸 수 있다. */
    APPROVED,
    /** 관리자가 가입을 거절함. */
    REJECTED,
    /** 관리자가 내보냄(강퇴). */
    REMOVED;

    /** 같은 사번으로 다시 가입 신청할 수 있는 상태인지(거절·강퇴). */
    public boolean canReapply() {
        return this == REJECTED || this == REMOVED;
    }
}
