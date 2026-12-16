package com.telescope.research.infra.kms;

import java.util.Map;

/** KMS 키가 설정되지 않았을 때(로컬 개발·테스트 기본). 암호화하지 않고, 부르면 예외를 던진다(D4: 로컬 마스터 키로 대신하지 않는다). */
public class DisabledSecretCipher implements SecretCipher {

    static final String MESSAGE = "AI_SETTINGS_KMS_KEY_ID가 설정되지 않아 API 키를 암호화할 수 없습니다.";

    @Override
    public boolean enabled() {
        return false;
    }

    @Override
    public String keyId() {
        return "";
    }

    @Override
    public byte[] encrypt(String plaintext, Map<String, String> context) {
        throw new IllegalStateException(MESSAGE);
    }

    @Override
    public String decrypt(byte[] ciphertext, Map<String, String> context) {
        throw new IllegalStateException(MESSAGE);
    }
}
