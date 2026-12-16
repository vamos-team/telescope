package com.telescope.research.aisetting.entity;

import com.telescope.common.entity.BaseTimeEntity;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

import java.time.LocalDateTime;
import java.util.UUID;

/**
 * 관리자가 등록한 LLM API 키(#986, docs/backend/admin-ai-settings.md 3장). 평문은 두지 않고 KMS 암호문만 둔다.
 * 만든 뒤 바꾸지 않고, 폐기 시각만 채운다(새 키로 바꾸거나 설정을 끌 때).
 */
@Getter
@Entity
@Table(name = "ai_api_key")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class AiApiKey extends BaseTimeEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    /** KMS 암호화 맥락에 넣는 참조. 행을 저장하기 전에 암호화하므로 {@code id} 대신 쓴다. */
    @Column(nullable = false, updatable = false)
    private UUID keyRef;

    @Column(nullable = false, updatable = false, length = 20)
    private String provider;

    /** KMS 암호문. 평문 키는 어디에도 저장하지 않는다. */
    @Column(nullable = false, updatable = false)
    private byte[] ciphertext;

    /** 암호화에 쓴 KMS 키. */
    @Column(nullable = false, updatable = false, length = 2048)
    private String kmsKeyId;

    /** 화면에 보여 줄 뒤 4자리. */
    @Column(nullable = false, updatable = false, length = 4)
    private String last4;

    /** 폐기 시각. 폐기된 키는 내부 API가 돌려주지 않는다. */
    private LocalDateTime revokedAt;

    @Column(updatable = false)
    private Long createdBy;

    /** 암호화한 키를 만든다. 암호화는 서비스가 먼저 {@code keyRef}로 한다. */
    public static AiApiKey create(UUID keyRef, String provider, byte[] ciphertext, String kmsKeyId, String last4, Long by) {
        AiApiKey key = new AiApiKey();
        key.keyRef = keyRef;
        key.provider = provider;
        key.ciphertext = ciphertext.clone();
        key.kmsKeyId = kmsKeyId;
        key.last4 = last4;
        key.createdBy = by;
        return key;
    }

    /** 폐기한다. 이미 폐기됐으면 처음 시각을 둔다. */
    public void revoke(LocalDateTime now) {
        if (revokedAt == null) {
            revokedAt = now;
        }
    }

    public boolean isRevoked() {
        return revokedAt != null;
    }

    /** 암호문 사본(배열을 밖에서 고치지 못하게). */
    public byte[] getCiphertext() {
        return ciphertext.clone();
    }
}
