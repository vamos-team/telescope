package com.telescope.auth.user.entity;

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

import java.time.Instant;

/**
 * 리프레시 토큰(#541). 원문은 저장하지 않고 SHA-256 해시만 둔다. 한 번 쓰면 지우고 새로 만든다(재발급).
 * 로그아웃 · 강퇴 때도 지운다. 규약은 {@code docs/backend/auth.md} 9장.
 *
 * <p>발급 시각은 공통 {@code createdAt}(JPA 감사)을 쓴다. 행을 고치지 않으므로 {@code updatedAt}은 발급 시각과 같다.
 * 만료 판단은 서비스의 {@code Clock}으로 정한 {@code expiresAt}(시간대 포함)과만 견준다.
 */
@Getter
@Entity
@Table(name = "refresh_token")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class RefreshToken extends BaseTimeEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "user_id", nullable = false)
    private Long userId;

    /** 토큰 원문의 SHA-256 해시(16진수 64자) */
    @Column(name = "token_hash", nullable = false, unique = true, length = 64)
    private String tokenHash;

    @Column(name = "expires_at", nullable = false)
    private Instant expiresAt;

    public RefreshToken(Long userId, String tokenHash, Instant expiresAt) {
        this.userId = userId;
        this.tokenHash = tokenHash;
        this.expiresAt = expiresAt;
    }

    /** {@code now}에 만료됐는지. 만료 시각과 같으면 만료로 본다. */
    public boolean isExpiredAt(Instant now) {
        return !now.isBefore(expiresAt);
    }
}
