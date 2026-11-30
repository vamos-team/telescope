package com.telescope.auth.user.entity;

/** 가입 승인 상태(#228). {@link #PENDING}이면 관리자가 승인할 때까지 로그인할 수 없다. */
public enum UserStatus {
    PENDING,
    APPROVED
}
