package com.telescope.auth.user.dto;

/**
 * 회원 상태 조회(내부 API, #516). canvas · research가 토큰을 받은 뒤 이 회원이 지금 쓸 수 있는지 볼 때 쓴다.
 *
 * @param id     사용자 ID
 * @param status {@code PENDING} · {@code APPROVED} · {@code REJECTED} · {@code REMOVED}. {@code APPROVED}만 쓸 수 있다
 */
public record UserStatusResponse(Long id, String status) {
}
