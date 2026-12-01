package com.telescope.common.auth;

/**
 * 지금 요청을 보낸 인증된 사용자를 알려 준다.
 *
 * <p>기능 패키지는 인증 방식(JWT 등)을 몰라도 이 인터페이스로 사용자 ID를 얻는다.
 * 구현은 JWT 검증 결과를 읽는 {@link SecurityContextCurrentUserProvider}다. 구현 빈이 없으면
 * {@link UnauthenticatedCurrentUserProvider}가 항상 인증 실패를 낸다.
 */
public interface CurrentUserProvider {

    /**
     * 인증된 사용자의 숫자 ID를 돌려준다.
     *
     * @throws com.telescope.common.exception.BusinessException 인증되지 않았으면 {@code A002}
     */
    Long currentUserId();

    /**
     * 지금 사용자가 관리자({@code ADMIN})인지. 역할을 알 수 없는 구현(테스트용 대역 등)은 관리자가 아닌 것으로 본다.
     * 관리자 전용 경로는 {@code @PreAuthorize("hasRole('ADMIN')")}로 막고, 이 메서드는 서비스 안에서 대상에 따라
     * 관리자만 허용해야 할 때 쓴다(예: 작업 상태 조회 #151).
     */
    default boolean isAdmin() {
        return false;
    }
}
