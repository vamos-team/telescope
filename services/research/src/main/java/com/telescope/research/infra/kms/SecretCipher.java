package com.telescope.research.infra.kms;

import java.util.Map;

/**
 * 짧은 비밀 값(API 키)을 암호화·복호화한다(#986, docs/backend/admin-ai-settings.md 6장).
 *
 * <p>암호화 맥락(context)은 암호문과 함께 묶인다. 복호화할 때 같은 맥락을 주지 않으면 실패하므로, 암호문을 다른 행으로 옮겨 쓸 수 없다.
 * 맥락에는 비밀이 아닌 값(용도·키 참조·제공자)만 넣는다. KMS 접근 기록(CloudTrail)에 그대로 남는다.
 */
public interface SecretCipher {

    /** 암호화를 쓸 수 있는지. KMS 키가 설정되지 않았으면 {@code false}이고 관리자 키 등록을 막는다(D4). */
    boolean enabled();

    /** 암호화에 쓰는 키의 식별자(KMS 키 ARN 등). 꺼져 있으면 빈 문자열. */
    String keyId();

    /**
     * 평문을 암호화한다.
     *
     * @throws IllegalStateException 꺼져 있을 때
     */
    byte[] encrypt(String plaintext, Map<String, String> context);

    /**
     * 암호문을 평문으로 되돌린다. 평문은 호출한 쪽이 응답으로만 쓰고 저장·기록하지 않는다.
     *
     * @throws IllegalStateException 꺼져 있을 때
     */
    String decrypt(byte[] ciphertext, Map<String, String> context);
}
