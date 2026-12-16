package com.telescope.research.infra.auth;

/**
 * 로그인한 회원의 비밀번호를 다시 확인한다(#986, D5). 비밀번호는 auth 서비스에만 있어 research는 auth 내부 API에 묻는다.
 */
public interface PasswordChecker {

    /**
     * 비밀번호가 맞으면 그대로 돌아가고, 아니면 예외를 던진다.
     *
     * @throws com.telescope.common.exception.BusinessException 틀리면 {@code S001}(403), 잠겨 있으면 {@code A006}(429),
     *                                                          auth에 닿지 못하면 {@code S004}(503)
     */
    void verify(Long userId, String password);
}
