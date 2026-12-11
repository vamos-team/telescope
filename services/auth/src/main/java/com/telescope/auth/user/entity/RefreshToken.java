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

import java.time.Duration;
import java.time.Instant;
import java.util.UUID;

/**
 * 리프레시 토큰(#541). 원문은 저장하지 않고 SHA-256 해시만 둔다. 한 번 쓰면 새로 만들고(재발급), 쓴 행은 만료까지 남겨
 * 다시 쓰이는지 본다(#920). 로그아웃 · 재사용 감지 때는 같은 묶음을, 강퇴 때는 회원의 행을 모두 지운다.
 * 규약은 {@code docs/backend/auth.md} 9장.
 *
 * <p>발급 시각은 공통 {@code createdAt}(JPA 감사)을 쓴다. 만료 · 사용 판단은 서비스의 {@code Clock}으로 정한
 * {@code expiresAt} · {@code usedAt}(시간대 포함)으로만 한다.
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

    /** 한 번의 로그인에서 재발급으로 이어진 토큰 묶음(#920) */
    @Column(name = "family_id", nullable = false, updatable = false)
    private UUID familyId;

    /** 처음 쓴(재발급한) 시각. 아직 안 썼으면 null */
    @Column(name = "used_at")
    private Instant usedAt;

    public RefreshToken(Long userId, UUID familyId, String tokenHash, Instant expiresAt) {
        this.userId = userId;
        this.familyId = familyId;
        this.tokenHash = tokenHash;
        this.expiresAt = expiresAt;
    }

    /** {@code now}에 만료됐는지. 만료 시각과 같으면 만료로 본다. */
    public boolean isExpiredAt(Instant now) {
        return !now.isBefore(expiresAt);
    }

    /**
     * 토큰을 쓴다. 이미 썼어도 처음 쓴 때부터 {@code grace}가 지나기 전이면 받아 준다. 다시 써도 처음 쓴 시각은 그대로라 유예가 늘지 않는다.
     *
     * @return 써도 되면 true, 유예가 지난 재사용이면 false
     */
    public boolean use(Instant now, Duration grace) {
        if (usedAt == null) {
            usedAt = now;
            return true;
        }
        return now.isBefore(usedAt.plus(grace));
    }
}
