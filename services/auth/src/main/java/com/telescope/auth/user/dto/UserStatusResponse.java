package com.telescope.auth.user.dto;

import java.time.Instant;

/**
 * 회원 상태 조회(내부 API, #516). canvas · research가 토큰을 받은 뒤 이 회원이 지금 쓸 수 있는지 볼 때 쓴다.
 *
 * @param id        사용자 ID
 * @param status    {@code PENDING} · {@code APPROVED} · {@code REJECTED} · {@code REMOVED}. {@code APPROVED}만 쓸 수 있다
 * @param removedAt 마지막으로 강퇴된 시각. 이보다 먼저(같은 초 포함) 발급한 토큰은 다시 승인돼도 막는다. 강퇴된 적이 없으면 {@code null}
 */
public record UserStatusResponse(Long id, String status, Instant removedAt) {
}
