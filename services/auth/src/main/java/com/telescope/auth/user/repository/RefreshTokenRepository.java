package com.telescope.auth.user.repository;

import com.telescope.auth.user.entity.RefreshToken;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.time.Instant;
import java.util.Optional;

public interface RefreshTokenRepository extends JpaRepository<RefreshToken, Long> {

    Optional<RefreshToken> findByTokenHash(String tokenHash);

    /**
     * 토큰 하나를 지운다. 지운 행 수를 돌려준다. 같은 토큰으로 동시에 재발급해도 한 요청만 1을 받아,
     * 한 토큰으로 새 토큰이 두 번 나가지 않는다.
     */
    @Modifying(flushAutomatically = true, clearAutomatically = true)
    @Query("delete from RefreshToken r where r.id = :id")
    int deleteOne(@Param("id") Long id);

    /** 토큰을 해시로 지운다(로그아웃). 없으면 0 */
    @Modifying(flushAutomatically = true, clearAutomatically = true)
    @Query("delete from RefreshToken r where r.tokenHash = :tokenHash")
    int deleteByHash(@Param("tokenHash") String tokenHash);

    /** 회원의 토큰을 모두 지운다(강퇴) */
    @Modifying(flushAutomatically = true, clearAutomatically = true)
    @Query("delete from RefreshToken r where r.userId = :userId")
    int deleteAllOfUser(@Param("userId") Long userId);

    /** 회원의 만료된 토큰을 지운다. 새 토큰을 줄 때 같이 불러 쌓이지 않게 한다 */
    @Modifying(flushAutomatically = true, clearAutomatically = true)
    @Query("delete from RefreshToken r where r.userId = :userId and r.expiresAt <= :now")
    int deleteExpiredOfUser(@Param("userId") Long userId, @Param("now") Instant now);
}
