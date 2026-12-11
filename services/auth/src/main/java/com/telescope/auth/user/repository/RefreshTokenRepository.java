package com.telescope.auth.user.repository;

import com.telescope.auth.user.entity.RefreshToken;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.time.Instant;
import java.util.Optional;
import java.util.UUID;

public interface RefreshTokenRepository extends JpaRepository<RefreshToken, Long> {

    Optional<RefreshToken> findByTokenHash(String tokenHash);

    /** 토큰 주인만 읽는다. 회원 행을 먼저 잠근 뒤 토큰을 읽어야 해서, 잠그기 전에는 엔티티를 올리지 않는다 */
    @Query("select r.userId from RefreshToken r where r.tokenHash = :tokenHash")
    Optional<Long> findUserIdByTokenHash(@Param("tokenHash") String tokenHash);

    /** 묶음이 폐기되지 않았는지. 쓴 토큰의 행도 남아 있으므로, 하나도 없으면 폐기된 것이다 */
    boolean existsByFamilyId(UUID familyId);

    /** 한 로그인에서 이어진 토큰을 모두 지운다(로그아웃 · 재사용 감지) */
    @Modifying(flushAutomatically = true, clearAutomatically = true)
    @Query("delete from RefreshToken r where r.familyId = :familyId")
    int deleteFamily(@Param("familyId") UUID familyId);

    /** 회원의 토큰을 모두 지운다(강퇴) */
    @Modifying(flushAutomatically = true, clearAutomatically = true)
    @Query("delete from RefreshToken r where r.userId = :userId")
    int deleteAllOfUser(@Param("userId") Long userId);

    /** 회원의 만료된 토큰을 지운다. 새 토큰을 줄 때 같이 불러 쌓이지 않게 한다 */
    @Modifying(flushAutomatically = true, clearAutomatically = true)
    @Query("delete from RefreshToken r where r.userId = :userId and r.expiresAt <= :now")
    int deleteExpiredOfUser(@Param("userId") Long userId, @Param("now") Instant now);
}
