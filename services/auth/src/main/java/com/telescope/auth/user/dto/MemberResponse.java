package com.telescope.auth.user.dto;

import com.telescope.auth.user.entity.User;

import java.time.LocalDateTime;

/**
 * 회원 관리 목록의 한 명(#228). 관리자만 받는다. 비밀번호 해시는 담지 않는다.
 *
 * @param status      {@code PENDING}(승인 대기), {@code APPROVED}, {@code REJECTED}(거절), {@code REMOVED}(강퇴)
 * @param createdAt   가입 시각
 * @param reappliedAt 거절·강퇴 뒤 마지막으로 다시 신청한 시각(#535). 처음 가입이면 {@code null}. 승인 뒤에도 남는다
 */
public record MemberResponse(Long id, String employeeNo, String name, String dept, String job, String role,
                             String status, LocalDateTime createdAt, LocalDateTime reappliedAt) {

    public static MemberResponse from(User user) {
        return new MemberResponse(user.getId(), user.getEmployeeNo(), user.getName(), user.getDept(), user.getJob(),
                user.getRole().name(), user.getStatus().name(), user.getCreatedAt(), user.getReappliedAt());
    }
}
