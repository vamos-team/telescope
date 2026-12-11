package com.telescope.auth.user.service;

import com.telescope.auth.user.entity.RefreshToken;
import com.telescope.auth.user.repository.RefreshTokenRepository;
import com.telescope.auth.user.repository.UserRepository;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import lombok.extern.slf4j.Slf4j;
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
import java.util.Optional;
import java.util.UUID;

/**
 * 리프레시 토큰 발급 · 사용 · 폐기(#541). 토큰은 무작위 32바이트(Base64 URL)이고, DB에는 SHA-256 해시만 둔다.
 * 한 번 쓰면 새로 주고, 쓴 토큰이 유예 시간 뒤에 다시 오면 탈취로 보고 그 로그인의 토큰을 모두 폐기한다(#920).
 * 규약은 {@code docs/backend/auth.md} 9장.
 *
 * <p>쓰기 · 발급 · 폐기는 모두 회원 행을 먼저 잠근다. 잠그지 않으면 폐기가 묶음을 지우는 사이 재발급이 새 토큰을 저장해 폐기를 피해 남는다.
 */
@Slf4j
@Service
@EnableConfigurationProperties(RefreshTokenProperties.class)
public class RefreshTokenService {

    private static final int TOKEN_BYTES = 32;

    private final RefreshTokenRepository repository;
    private final UserRepository userRepository;
    private final RefreshTokenProperties properties;
    private final Clock clock;
    private final SecureRandom random = new SecureRandom();

    public RefreshTokenService(RefreshTokenRepository repository, UserRepository userRepository,
                               RefreshTokenProperties properties, Clock clock) {
        this.repository = repository;
        this.userRepository = userRepository;
        this.properties = properties;
        this.clock = clock;
    }

    /** 새로 준 리프레시 토큰. {@code token}은 원문이라 응답에만 싣고 저장하거나 로그에 남기지 않는다. */
    public record Issued(String token, long expiresInSeconds) {
    }

    /** 쓴 토큰의 주인과 묶음. 이 묶음을 이어 새 토큰을 준다({@link #issueNext}) */
    public record Consumed(Long userId, UUID familyId) {
    }

    /** 로그인한 회원에게 새 묶음의 첫 토큰을 준다. 회원 행을 잠근 트랜잭션에서 부른다({@link TokenIssuer}). */
    @Transactional
    public Issued issue(Long userId) {
        return issue(userId, UUID.randomUUID());
    }

    /**
     * 쓴 토큰의 묶음을 이어 새 토큰을 준다(재발급). 회원 행을 잠근 트랜잭션에서 부른다({@link TokenIssuer}).
     *
     * @throws BusinessException 토큰을 쓴 뒤 그 묶음이 폐기됐으면(로그아웃 · 재사용 감지 · 강퇴) {@code A011}
     */
    @Transactional
    public Issued issueNext(Consumed used) {
        if (!repository.existsByFamilyId(used.familyId())) {
            throw new BusinessException(ErrorCode.REFRESH_TOKEN_INVALID);
        }
        return issue(used.userId(), used.familyId());
    }

    /** 그 회원의 만료된 토큰은 함께 지운다. */
    private Issued issue(Long userId, UUID familyId) {
        Instant now = clock.instant();
        repository.deleteExpiredOfUser(userId, now);
        byte[] bytes = new byte[TOKEN_BYTES];
        random.nextBytes(bytes);
        String token = Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
        repository.save(new RefreshToken(userId, familyId, hash(token), now.plus(properties.expiry())));
        return new Issued(token, properties.expiry().toSeconds());
    }

    /**
     * 토큰을 쓴다. 이미 쓴 토큰도 유예 시간 안이면 받아 준다. 서버는 재발급했는데 화면이 응답을 못 받은 경우(연결 끊김 · 새로고침)다.
     * 유예 시간이 지난 뒤 다시 오면 탈취로 보고 그 로그인에서 이어진 토큰을 모두 폐기한다(다른 기기의 로그인은 그대로).
     *
     * <p>{@code A011}을 던져도 폐기는 남아야 하므로 되돌리지 않는다.
     *
     * @throws BusinessException 없거나 만료 · 폐기 · 재사용된 토큰이면 {@code A011}. 어느 경우인지 구분하지 않는다
     */
    @Transactional(noRollbackFor = BusinessException.class)
    public Consumed consume(String token) {
        Instant now = clock.instant();
        RefreshToken found = findLocked(token)
                .filter((t) -> !t.isExpiredAt(now))
                .orElseThrow(() -> new BusinessException(ErrorCode.REFRESH_TOKEN_INVALID));
        if (!found.use(now, properties.reuseGrace())) {
            log.warn("이미 쓴 리프레시 토큰이 다시 와서 그 로그인을 폐기함: userId={}, familyId={}", found.getUserId(), found.getFamilyId());
            repository.deleteFamily(found.getFamilyId());
            throw new BusinessException(ErrorCode.REFRESH_TOKEN_INVALID);
        }
        return new Consumed(found.getUserId(), found.getFamilyId());
    }

    /** 토큰과 그 로그인에서 이어진 토큰을 모두 폐기한다(로그아웃). 없거나 이미 폐기됐어도 그대로 끝난다. */
    @Transactional
    public void revoke(String token) {
        findLocked(token).ifPresent((t) -> repository.deleteFamily(t.getFamilyId()));
    }

    /** 회원 행을 잠근 뒤 토큰을 읽는다. 기다리는 동안 폐기됐으면 비어 있다 */
    private Optional<RefreshToken> findLocked(String token) {
        String tokenHash = hash(token);
        return repository.findUserIdByTokenHash(tokenHash)
                .flatMap(userRepository::findByIdForUpdate)
                .flatMap((user) -> repository.findByTokenHash(tokenHash));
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
