package com.telescope.auth.user.service;

import com.telescope.auth.user.entity.RefreshToken;
import com.telescope.auth.user.entity.User;
import com.telescope.auth.user.entity.UserRole;
import com.telescope.auth.user.entity.UserStatus;
import com.telescope.auth.user.repository.RefreshTokenRepository;
import com.telescope.auth.user.repository.UserRepository;
import com.telescope.common.auth.JwtTokenProvider;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.test.TestcontainersConfig;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoSpyBean;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doThrow;

/**
 * 토큰 발급과 강퇴 · 로그아웃이 겹칠 때(#541 검토, #920). 모두 회원 행을 잠가 한 줄로 서므로, 강퇴 중에 발급된 리프레시 토큰이 강퇴를 피해 남지 않는다.
 * 두 트랜잭션을 실제로 겹치게 하려고 테스트 트랜잭션을 쓰지 않고, 만든 회원은 끝나고 지운다.
 */
@SpringBootTest
@Import(TestcontainersConfig.class)
class TokenIssueRemoveLockIntegrationTest {

    @Autowired TokenIssuer tokenIssuer;
    @Autowired UserService userService;
    @Autowired RefreshTokenService refreshTokenService;
    @Autowired JdbcTemplate jdbc;
    @MockitoSpyBean JwtTokenProvider tokenProvider;
    @Autowired UserRepository userRepository;
    @Autowired RefreshTokenRepository refreshTokenRepository;
    @Autowired PlatformTransactionManager transactionManager;

    final ExecutorService pool = Executors.newFixedThreadPool(2);
    Long userId;

    @BeforeEach
    void setUp() {
        userId = userRepository.save(User.create("LK001", "hash", "잠금회원", null, null, UserRole.USER)).getId();
    }

    @AfterEach
    void tearDown() {
        pool.shutdownNow();
        userRepository.deleteById(userId);  // 리프레시 토큰은 회원 FK로 함께 지워진다
    }

    @Test
    void 발급_중에_강퇴하면_발급이_끝날_때까지_기다렸다가_그_토큰까지_지운다() throws Exception {
        CountDownLatch issued = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        Future<?> issuing = pool.submit(() -> inTransaction(() -> {
            tokenIssuer.issue(userId);
            issued.countDown();
            await(release);  // 발급 트랜잭션을 열어 둔 채 강퇴를 부른다
        }));
        assertThat(issued.await(10, TimeUnit.SECONDS)).isTrue();

        Future<?> removing = pool.submit(() -> userService.remove(userId));
        // 발급이 회원 행을 잡고 있어 강퇴는 기다린다(잠그지 않으면 바로 끝나 발급된 토큰이 남는다)
        assertThatThrownBy(() -> removing.get(500, TimeUnit.MILLISECONDS)).isInstanceOf(TimeoutException.class);

        release.countDown();
        issuing.get(10, TimeUnit.SECONDS);
        removing.get(10, TimeUnit.SECONDS);

        assertThat(userRepository.findById(userId).orElseThrow().getStatus()).isEqualTo(UserStatus.REMOVED);
        assertThat(refreshTokenRepository.findAll()).noneMatch((t) -> t.getUserId().equals(userId));
    }

    @Test
    void 강퇴_중에_발급하면_강퇴가_끝날_때까지_기다렸다가_A009로_막는다() throws Exception {
        CountDownLatch removed = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        Future<?> removing = pool.submit(() -> inTransaction(() -> {
            userService.remove(userId);
            removed.countDown();
            await(release);
        }));
        assertThat(removed.await(10, TimeUnit.SECONDS)).isTrue();

        Future<?> issuing = pool.submit(() -> tokenIssuer.issue(userId));
        assertThatThrownBy(() -> issuing.get(500, TimeUnit.MILLISECONDS)).isInstanceOf(TimeoutException.class);

        release.countDown();
        removing.get(10, TimeUnit.SECONDS);
        assertThatThrownBy(() -> issuing.get(10, TimeUnit.SECONDS))
                .isInstanceOf(ExecutionException.class)
                .cause().isInstanceOfSatisfying(BusinessException.class,
                        (e) -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.ACCOUNT_REMOVED));
        assertThat(refreshTokenRepository.findAll()).noneMatch((t) -> t.getUserId().equals(userId));
    }

    /** 발급이 실패하면 쓴 기록도 되돌린다(#920 리뷰). 되돌리지 않으면 유예가 지난 뒤 정상 재시도가 탈취로 보인다 */
    @Test
    void 재발급이_서버_오류로_실패하면_토큰은_안_쓴_것으로_남는다() {
        String token = tokenIssuer.issue(userId).refreshToken();
        doThrow(new IllegalStateException("발급 실패")).when(tokenProvider).issue(eq(userId), anyString());

        assertThatThrownBy(() -> tokenIssuer.reissue(token)).isInstanceOf(IllegalStateException.class);

        assertThat(tokensOfUser()).singleElement().satisfies((t) -> assertThat(t.getUsedAt()).isNull());
        Mockito.reset(tokenProvider);
        assertThat(tokenIssuer.reissue(token).refreshToken()).isNotEqualTo(token);
    }

    @Test
    void 승인됨이_아니어서_거절되면_토큰은_쓴_것으로_남는다() {
        String token = tokenIssuer.issue(userId).refreshToken();
        jdbc.update("update users set status = 'PENDING' where id = ?", userId);

        assertThatThrownBy(() -> tokenIssuer.reissue(token)).isInstanceOfSatisfying(BusinessException.class,
                (e) -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.ACCOUNT_PENDING_APPROVAL));

        assertThat(tokensOfUser()).singleElement().satisfies((t) -> assertThat(t.getUsedAt()).isNotNull());
    }

    /** 재사용 감지 · 로그아웃이 묶음을 지우는 사이 재발급이 새 토큰을 남기지 않는다(#920) */
    @Test
    void 재발급_중에_로그아웃하면_기다렸다가_새_토큰까지_지운다() throws Exception {
        String token = tokenIssuer.issue(userId).refreshToken();
        CountDownLatch issued = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        Future<?> issuing = pool.submit(() -> inTransaction(() -> {
            tokenIssuer.reissue(token);
            issued.countDown();
            await(release);
        }));
        assertThat(issued.await(10, TimeUnit.SECONDS)).isTrue();

        Future<?> revoking = pool.submit(() -> refreshTokenService.revoke(token));
        assertThatThrownBy(() -> revoking.get(500, TimeUnit.MILLISECONDS)).isInstanceOf(TimeoutException.class);

        release.countDown();
        issuing.get(10, TimeUnit.SECONDS);
        revoking.get(10, TimeUnit.SECONDS);
        assertThat(refreshTokenRepository.findAll()).noneMatch((t) -> t.getUserId().equals(userId));
    }

    /** 폐기는 A011을 던지면서도 커밋돼야 한다. 테스트 트랜잭션 없이 실제 커밋으로 확인한다 */
    @Test
    void 재사용을_감지하면_오류를_던져도_폐기가_커밋된다() {
        String token = tokenIssuer.issue(userId).refreshToken();
        tokenIssuer.reissue(token);
        jdbc.update("update refresh_token set used_at = used_at - interval '2 minutes' where user_id = ? and used_at is not null", userId);

        assertThatThrownBy(() -> tokenIssuer.reissue(token)).isInstanceOf(BusinessException.class);

        assertThat(refreshTokenRepository.findAll()).noneMatch((t) -> t.getUserId().equals(userId));
    }

    @Test
    void 같은_토큰으로_동시에_재발급하면_유예_안이라_둘_다_받는다() throws Exception {
        String token = tokenIssuer.issue(userId).refreshToken();

        Future<String> a = pool.submit(() -> tokenIssuer.reissue(token).refreshToken());
        Future<String> b = pool.submit(() -> tokenIssuer.reissue(token).refreshToken());

        assertThat(a.get(10, TimeUnit.SECONDS)).isNotEqualTo(b.get(10, TimeUnit.SECONDS));
    }

    private List<RefreshToken> tokensOfUser() {
        return refreshTokenRepository.findAll().stream().filter((t) -> t.getUserId().equals(userId)).toList();
    }

    private void inTransaction(Runnable work) {
        new TransactionTemplate(transactionManager).executeWithoutResult((status) -> work.run());
    }

    private static void await(CountDownLatch latch) {
        try {
            latch.await(10, TimeUnit.SECONDS);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }
}
