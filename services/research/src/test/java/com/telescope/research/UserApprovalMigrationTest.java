package com.telescope.research;

import com.telescope.common.test.TestcontainersConfig;
import org.flywaydb.core.Flyway;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.context.annotation.Import;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.SingleConnectionDataSource;
import org.springframework.test.context.ContextConfiguration;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.testcontainers.postgresql.PostgreSQLContainer;

import java.time.Instant;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/**
 * V18(가입 승인 상태, #228)이 이미 가입된 계정을 모두 승인됨으로 채우고, 이후 행은 상태를 꼭 넣게 하는지.
 * V25(거절·강퇴 상태, #515)가 새 상태를 받는지, V26(강퇴 시각, #516) · V28(재신청 시각, #535)이 기존 회원을 비워 두는지,
 * V29(리프레시 토큰, #541)이 해시 중복을 막고 회원을 지우면 토큰도 지우는지.
 *
 * <p>V17이 {@code auth} 스키마 이름을 고정해 쓰므로 임시 스키마 대신 같은 컨테이너에 임시 데이터베이스를 만들어
 * V17까지 올리고, 계정을 넣은 뒤 V18을 적용해 본다. 끝나면 임시 데이터베이스를 지운다.
 */
@DataJpaTest
@ContextConfiguration(classes = ResearchApplication.class)
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import(TestcontainersConfig.class)
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class UserApprovalMigrationTest {

    private static final String DB = "v18_check";

    @Autowired PostgreSQLContainer postgres;
    @Autowired JdbcTemplate jdbc;

    SingleConnectionDataSource scratch;

    @AfterEach
    void dropDatabase() {
        if (scratch != null) scratch.destroy();
        jdbc.execute("DROP DATABASE IF EXISTS " + DB);
    }

    @Test
    void 기존_계정은_모두_승인됨이고_새_행은_상태를_꼭_넣어야_한다() throws Exception {
        JdbcTemplate db = scratchDatabase();

        migrate("17");
        db.update("insert into auth.users (employee_no, password_hash, name, role) values ('E1', 'x', '관리', 'ADMIN')");
        db.update("insert into auth.users (employee_no, password_hash, name, role) values ('E2', 'x', '회원', 'USER')");

        migrate("18");

        assertThat(db.queryForList("select status from auth.users order by employee_no", String.class))
                .containsExactly("APPROVED", "APPROVED");
        assertThatThrownBy(() -> db.update(
                "insert into auth.users (employee_no, password_hash, name, role) values ('E3', 'x', '새', 'USER')"))
                .isInstanceOf(DataIntegrityViolationException.class);  // 기본값 없음: 앱이 상태를 정해 넣는다
        assertThatThrownBy(() -> db.update(
                "insert into auth.users (employee_no, password_hash, name, role, status) values ('E4', 'x', '새', 'USER', 'WAIT')"))
                .isInstanceOf(DataIntegrityViolationException.class);  // 정해진 값만
        db.update("insert into auth.users (employee_no, password_hash, name, role, status) values ('E5', 'x', '새', 'USER', 'PENDING')");
    }

    /** V25(#515)가 거절(REJECTED)·강퇴(REMOVED) 상태를 받고, 정해지지 않은 값은 여전히 막는지. */
    @Test
    void 거절_강퇴_상태를_넣을_수_있고_그_밖의_값은_막는다() {
        JdbcTemplate db = scratchDatabase();
        migrate("25");

        for (String status : new String[] {"PENDING", "APPROVED", "REJECTED", "REMOVED"}) {
            db.update("insert into auth.users (employee_no, password_hash, name, role, status) values (?, 'x', '새', 'USER', ?)",
                    "S-" + status, status);
        }
        assertThatThrownBy(() -> db.update(
                "insert into auth.users (employee_no, password_hash, name, role, status) values ('S-X', 'x', '새', 'USER', 'WAIT')"))
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    /** V26(#516)이 강퇴 시각을 비워 둔 채 추가하고, 시간대를 담아 저장하는지. */
    @Test
    void 강퇴_시각은_기존_회원에게_비어_있고_시간대와_함께_저장된다() {
        JdbcTemplate db = scratchDatabase();
        migrate("25");
        db.update("insert into auth.users (employee_no, password_hash, name, role, status) values ('R1', 'x', '강퇴', 'USER', 'REMOVED')");

        migrate("26");

        assertThat(db.queryForObject("select removed_at from auth.users where employee_no = 'R1'", Object.class)).isNull();
        db.update("update auth.users set removed_at = '2026-12-07T10:00:00.5+09:00' where employee_no = 'R1'");
        assertThat(db.queryForObject("select extract(epoch from removed_at) from auth.users where employee_no = 'R1'", Double.class))
                .isEqualTo(Instant.parse("2026-12-07T01:00:00.5Z").toEpochMilli() / 1000.0);
    }

    /** V28(#535)이 재신청 시각을 기존 회원에게 비워 둔 채 추가하는지. */
    @Test
    void 재신청_시각은_기존_회원에게_비어_있다() {
        JdbcTemplate db = scratchDatabase();
        migrate("27");
        db.update("insert into auth.users (employee_no, password_hash, name, role, status) values ('P1', 'x', '대기', 'USER', 'PENDING')");

        migrate("28");

        assertThat(db.queryForObject("select reapplied_at from auth.users where employee_no = 'P1'", Object.class)).isNull();
        db.update("update auth.users set reapplied_at = '2026-12-07T10:00:00' where employee_no = 'P1'");
    }

    /** V29(#541): 같은 해시는 한 번만, 없는 회원의 토큰은 막고, 회원 행을 지우면 토큰도 함께 지운다. */
    @Test
    void 리프레시_토큰은_해시가_겹치지_않고_회원을_따른다() {
        JdbcTemplate db = scratchDatabase();
        migrate("29");
        Long userId = db.queryForObject("insert into auth.users (employee_no, password_hash, name, role, status) "
                + "values ('T1', 'x', '토큰', 'USER', 'APPROVED') returning id", Long.class);
        String insert = "insert into auth.refresh_token (user_id, token_hash, expires_at, created_at, updated_at) values (?, ?, now() + interval '14 days', now(), now())";

        db.update(insert, userId, "a".repeat(64));
        assertThatThrownBy(() -> db.update(insert, userId, "a".repeat(64))).isInstanceOf(DataIntegrityViolationException.class);
        assertThatThrownBy(() -> db.update(insert, 987_654_321L, "b".repeat(64))).isInstanceOf(DataIntegrityViolationException.class);
        db.update("delete from auth.users where id = ?", userId);
        assertThat(db.queryForObject("select count(*) from auth.refresh_token", Integer.class)).isZero();
    }

    /** V45(#920): 이미 있던 토큰과 예전 auth가 배포 중에 넣는 행은 저마다 다른 묶음이 되고, 아직 안 쓴 것으로 본다 */
    @Test
    void V45_전에_받은_리프레시_토큰은_안_쓴_서로_다른_묶음이_된다() {
        JdbcTemplate db = scratchDatabase();
        migrate("43");
        Long userId = db.queryForObject("insert into auth.users (employee_no, password_hash, name, role, status) "
                + "values ('T1', 'x', '토큰', 'USER', 'APPROVED') returning id", Long.class);
        String insert = "insert into auth.refresh_token (user_id, token_hash, expires_at, created_at, updated_at) values (?, ?, now() + interval '14 days', now(), now())";
        db.update(insert, userId, "a".repeat(64));
        db.update(insert, userId, "b".repeat(64));

        migrate("45");
        db.update(insert, userId, "c".repeat(64));

        assertThat(db.queryForObject("select count(distinct family_id) from auth.refresh_token where used_at is null", Integer.class)).isEqualTo(3);
    }

    /** 같은 컨테이너에 빈 임시 데이터베이스를 만들어 연결한다. 끝나면 {@link #dropDatabase()}가 지운다. */
    private JdbcTemplate scratchDatabase() {
        jdbc.execute("DROP DATABASE IF EXISTS " + DB);
        jdbc.execute("CREATE DATABASE " + DB);
        String url = postgres.getJdbcUrl().replaceFirst("/[^/?]+(\\?|$)", "/" + DB + "$1");
        scratch = new SingleConnectionDataSource(url, postgres.getUsername(), postgres.getPassword(), true);
        return new JdbcTemplate(scratch);
    }

    private void migrate(String target) {
        Flyway.configure().dataSource(scratch).defaultSchema("app").schemas("app").target(target).load().migrate();
    }
}
