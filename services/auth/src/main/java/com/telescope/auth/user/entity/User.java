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

    /** 가입 승인 상태(#228). 승인 대기면 로그인할 수 없다. */
    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private UserStatus status;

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

    /** 가입을 승인한다. 이미 승인됐으면 그대로 둔다. */
    public void approve() {
        status = UserStatus.APPROVED;
    }

    /** 관리자로 올린다. 승인된 계정만 올릴 수 있다(승인 대기 계정이 관리자가 되지 않게). */
    public void promoteToAdmin() {
        if (!isApproved()) {
            throw new IllegalStateException("승인되지 않은 계정은 관리자로 지정할 수 없습니다: id " + id);
        }
        role = UserRole.ADMIN;
    }
}
