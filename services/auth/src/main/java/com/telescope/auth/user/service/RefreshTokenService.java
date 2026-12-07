package com.telescope.auth.user.service;

import com.telescope.auth.user.entity.RefreshToken;
import com.telescope.auth.user.repository.RefreshTokenRepository;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.time.Clock;
import java.time.Instant;
import java.util.Base64;
import java.util.HexFormat;

/**
 * 리프레시 토큰 발급 · 사용 · 폐기(#541). 토큰은 무작위 32바이트(Base64 URL)이고, DB에는 SHA-256 해시만 둔다.
 * 한 번 쓰면 지우고 새로 준다. 규약은 {@code docs/backend/auth.md} 9장.
 */
@Service
@EnableConfigurationProperties(RefreshTokenProperties.class)
public class RefreshTokenService {

    private static final int TOKEN_BYTES = 32;

    private final RefreshTokenRepository repository;
    private final RefreshTokenProperties properties;
    private final Clock clock;
    private final SecureRandom random = new SecureRandom();

    public RefreshTokenService(RefreshTokenRepository repository, RefreshTokenProperties properties, Clock clock) {
        this.repository = repository;
        this.properties = properties;
        this.clock = clock;
    }

    /** 새로 준 리프레시 토큰. {@code token}은 원문이라 응답에만 싣고 저장하거나 로그에 남기지 않는다. */
    public record Issued(String token, long expiresInSeconds) {
    }

    /** 회원에게 새 토큰을 준다. 그 회원의 만료된 토큰은 함께 지운다. */
    @Transactional
    public Issued issue(Long userId) {
        Instant now = clock.instant();
        repository.deleteExpiredOfUser(userId, now);
        byte[] bytes = new byte[TOKEN_BYTES];
        random.nextBytes(bytes);
        String token = Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
        repository.save(new RefreshToken(userId, hash(token), now, now.plus(properties.expiry())));
        return new Issued(token, properties.expiry().toSeconds());
    }

    /**
     * 토큰을 쓴다. 맞으면 지우고(다시 쓸 수 없음) 회원 ID를 돌려준다.
     *
     * @throws BusinessException 없거나 만료 · 이미 쓴 토큰이면 {@code A011}
     */
    @Transactional
    public Long consume(String token) {
        RefreshToken found = repository.findByTokenHash(hash(token))
                .orElseThrow(() -> new BusinessException(ErrorCode.REFRESH_TOKEN_INVALID));
        // 먼저 지운다. 동시에 같은 토큰을 쓰면 한 요청만 지울 수 있다
        if (repository.deleteOne(found.getId()) == 0 || found.isExpiredAt(clock.instant())) {
            throw new BusinessException(ErrorCode.REFRESH_TOKEN_INVALID);
        }
        return found.getUserId();
    }

    /** 토큰을 폐기한다(로그아웃). 없거나 이미 폐기됐어도 그대로 끝난다. */
    @Transactional
    public void revoke(String token) {
        repository.deleteByHash(hash(token));
    }

    /** 회원의 토큰을 모두 폐기한다(강퇴). 다시 승인돼도 강퇴 전에 받은 토큰을 쓰지 못하게 한다. */
    @Transactional
    public void revokeAll(Long userId) {
        repository.deleteAllOfUser(userId);
    }

    static String hash(String token) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256").digest(token.getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(digest);
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256을 쓸 수 없습니다", e);
        }
    }
}
