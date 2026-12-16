package com.telescope.research.infra.kms;

import software.amazon.awssdk.core.SdkBytes;
import software.amazon.awssdk.services.kms.KmsClient;
import software.amazon.awssdk.services.kms.model.DecryptRequest;
import software.amazon.awssdk.services.kms.model.EncryptRequest;

import java.nio.charset.StandardCharsets;
import java.util.Map;

/**
 * AWS KMS로 직접 암호화한다(D2: API 키는 수백 바이트라 KMS 직접 암호화 한도 4KB 안이다. 봉투 암호화를 쓰지 않는다).
 * 자격증명은 SDK 기본 체인(배포는 research 전용 서비스 계정의 IRSA, #989)이다.
 */
public class KmsSecretCipher implements SecretCipher {

    private final KmsClient client;
    private final String keyId;

    public KmsSecretCipher(KmsClient client, String keyId) {
        this.client = client;
        this.keyId = keyId;
    }

    @Override
    public boolean enabled() {
        return true;
    }

    @Override
    public String keyId() {
        return keyId;
    }

    @Override
    public byte[] encrypt(String plaintext, Map<String, String> context) {
        return client.encrypt(EncryptRequest.builder()
                        .keyId(keyId)
                        .plaintext(SdkBytes.fromString(plaintext, StandardCharsets.UTF_8))
                        .encryptionContext(context)
                        .build())
                .ciphertextBlob().asByteArray();
    }

    /** 대칭 키 암호문은 어느 키로 암호화했는지 담고 있어 키 ID를 따로 주지 않는다(키를 교체해도 옛 암호문을 푼다). */
    @Override
    public String decrypt(byte[] ciphertext, Map<String, String> context) {
        return client.decrypt(DecryptRequest.builder()
                        .ciphertextBlob(SdkBytes.fromByteArray(ciphertext))
                        .encryptionContext(context)
                        .build())
                .plaintext().asUtf8String();
    }
}
