package com.telescope.auth.user.dto;

import com.telescope.auth.user.entity.User;

import java.time.Instant;
import java.time.LocalDateTime;

/**
 * 회원 관리 목록의 한 명(#228). 관리자만 받는다. 비밀번호 해시는 담지 않는다.
 *
 * @param status      {@code PENDING}(승인 대기), {@code APPROVED}, {@code REJECTED}(거절), {@code REMOVED}(강퇴)
 * @param createdAt   가입 시각
 * @param reappliedAt 거절·강퇴 뒤 마지막으로 다시 신청한 시각(#535). 처음 가입이면 {@code null}. 승인 뒤에도 남는다
 * @param removedAt   마지막으로 강퇴된 시각(#516, UTC). 강퇴된 적이 없으면 {@code null}. 재신청 · 승인 뒤에도 남아,
 *                    재신청이 예전 캔버스를 이어받는 강퇴 후 재신청인지(값 있음) 거절 후 재신청인지(값 없음) 가른다(#536 리뷰)
 */
public record MemberResponse(Long id, String employeeNo, String name, String dept, String job, String role,
                             String status, LocalDateTime createdAt, LocalDateTime reappliedAt,
                             Instant removedAt) {

    public static MemberResponse from(User user) {
        return new MemberResponse(user.getId(), user.getEmployeeNo(), user.getName(), user.getDept(), user.getJob(),
                user.getRole().name(), user.getStatus().name(), user.getCreatedAt(), user.getReappliedAt(),
                user.getRemovedAt());
    }
}
