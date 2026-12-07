package com.telescope.auth.user.entity;

import com.telescope.common.entity.BaseTimeEntity;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.DynamicUpdate;

import java.time.Instant;
import java.time.LocalDateTime;

/**
 * 로그인 사용자. 다른 테이블은 숫자 {@code id}로 참조한다.
 *
 * <p>사번({@code employeeNo})은 바뀌거나 형식이 달라질 수 있는 업무 값이라 키로 쓰지 않고 로그인·검색·표시에만 쓴다.
 * 부서·직무는 표시용이며 권한 판단에 쓰지 않는다.
 */
@Getter
@Entity
// 바뀐 컬럼만 UPDATE한다. 가입 승인(status)과 서버 기동 시 관리자 지정(role)이 같은 계정에 겹쳐도
// 한쪽 저장이 다른 쪽 값을 예전 값으로 덮어쓰지 않게 한다(#228)
@DynamicUpdate
@Table(name = "users")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class User extends BaseTimeEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false, unique = true, length = 100)
    private String employeeNo;

    @Column(nullable = false)
    private String passwordHash;

    @Column(nullable = false, length = 100)
    private String name;

    @Column(length = 100)
    private String dept;

    @Column(length = 100)
    private String job;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private UserRole role;

    /** 회원 상태(#228, #515). 승인됨이 아니면 로그인할 수 없다. */
    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private UserStatus status;

    /**
     * 마지막으로 강퇴된 시각(#516). 이보다 먼저 발급한 토큰은 다시 승인돼도 쓰지 못한다. 재신청 · 승인 뒤에도 지우지 않는다.
     * 강퇴된 적이 없으면 {@code null}.
     */
    private Instant removedAt;

    /**
     * 거절·강퇴된 사번으로 마지막으로 다시 가입 신청한 시각(#535). 관리자가 승인 대기 목록에서 재신청을 알아보게 한다.
     * 승인 뒤에도 지우지 않는다. 재신청한 적이 없으면 {@code null}.
     */
    private LocalDateTime reappliedAt;

    private User(String employeeNo, String passwordHash, String name, String dept, String job, UserRole role,
                 UserStatus status) {
        this.employeeNo = employeeNo;
        this.passwordHash = passwordHash;
        this.name = name;
        this.dept = dept;
        this.job = job;
        this.role = role;
        this.status = status;
    }

    /**
     * 승인된 사용자를 만든다(관리자 시드 등 서버가 직접 만드는 계정). {@code passwordHash}는 이미 해시한 값이어야 한다.
     * 평문을 넘기지 않는다.
     */
    public static User create(String employeeNo, String passwordHash, String name, String dept, String job,
                              UserRole role) {
        return new User(employeeNo, passwordHash, name, dept, job, role, UserStatus.APPROVED);
    }

    /** 회원가입한 사용자를 만든다. 역할은 항상 {@code USER}이고 관리자가 승인할 때까지 승인 대기다. */
    public static User signUp(String employeeNo, String passwordHash, String name, String dept, String job) {
        return new User(employeeNo, passwordHash, name, dept, job, UserRole.USER, UserStatus.PENDING);
    }

    public boolean isApproved() {
        return status == UserStatus.APPROVED;
    }

    /** 가입을 승인한다. 이미 승인됐으면 그대로 둔다. 거절·강퇴된 회원도 승인하면 승인됨으로 돌아간다. */
    public void approve() {
        status = UserStatus.APPROVED;
    }

    /**
     * 가입을 거절한다(#515). 승인 대기 회원만 거절할 수 있고, 이미 거절됐으면 그대로 둔다.
     *
     * @throws IllegalStateException 승인 대기·거절이 아닌 회원(승인된 회원은 강퇴로 내보낸다)
     */
    public void reject() {
        if (status != UserStatus.PENDING && status != UserStatus.REJECTED) {
            throw new IllegalStateException("승인 대기 회원만 거절할 수 있습니다.");
        }
        status = UserStatus.REJECTED;
    }

    /**
     * 내보낸다(강퇴, #515). 승인된 일반 회원만 내보낼 수 있고, 이미 강퇴됐으면 그대로 둔다.
     * 관리자는 내보내지 않는다(관리자를 내리는 기능이 없어 관리자끼리 서로 내보내지 못하게 한다).
     *
     * <p>강퇴한 시각을 남겨, 강퇴 전에 받은 토큰이 다시 승인된 뒤에도 쓰이지 않게 한다(#516).
     *
     * @param now 강퇴 시각
     * @throws IllegalStateException 관리자이거나 승인된 회원·강퇴된 회원이 아닐 때
     */
    public void remove(Instant now) {
        if (role == UserRole.ADMIN) {
            throw new IllegalStateException("관리자는 강퇴할 수 없습니다.");
        }
        if (status != UserStatus.APPROVED && status != UserStatus.REMOVED) {
            throw new IllegalStateException("승인된 회원만 강퇴할 수 있습니다.");
        }
        if (status == UserStatus.APPROVED) {
            removedAt = now;
        }
        status = UserStatus.REMOVED;
    }

    /**
     * 거절·강퇴된 사번으로 다시 가입 신청한다(#515). 같은 행을 새 정보로 덮고 승인 대기로 되돌린다.
     * ID를 그대로 두어, 예전에 남긴 캔버스·메모의 작성자 연결이 유지된다. {@code passwordHash}는 해시한 값이어야 한다.
     * 재신청 시각을 남겨 관리자가 처음 가입과 구분하게 한다(#535).
     *
     * @param now 재신청 시각
     * @throws IllegalStateException 거절·강퇴 상태가 아닐 때
     */
    public void reapply(String passwordHash, String name, String dept, String job, LocalDateTime now) {
        if (!status.canReapply()) {
            throw new IllegalStateException("거절·강퇴된 회원만 다시 신청할 수 있습니다.");
        }
        this.passwordHash = passwordHash;
        this.name = name;
        this.dept = dept;
        this.job = job;
        this.status = UserStatus.PENDING;
        this.reappliedAt = now;
    }

    /** 관리자로 올린다. 승인된 계정만 올릴 수 있다(승인 대기 계정이 관리자가 되지 않게). */
    public void promoteToAdmin() {
        if (!isApproved()) {
            throw new IllegalStateException("승인되지 않은 계정은 관리자로 지정할 수 없습니다: id " + id);
        }
        role = UserRole.ADMIN;
    }
}
