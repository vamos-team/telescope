package com.telescope.auth.user.repository;

import com.telescope.auth.user.entity.User;
import com.telescope.auth.user.entity.UserStatus;
import org.springframework.data.domain.Limit;
import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.List;
import java.util.Optional;

public interface UserRepository extends JpaRepository<User, Long> {

    /** 로그인할 때 사번으로 사용자를 찾는다. */
    Optional<User> findByEmployeeNo(String employeeNo);

    /**
     * 회원 행을 잠그고 읽는다. 트랜잭션 안에서 호출해야 한다.
     * 토큰 발급과 강퇴를 한 줄로 세워, 강퇴 중에 발급된 리프레시 토큰이 강퇴를 피해 남지 않게 한다(#541).
     */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select u from User u where u.id = :id")
    Optional<User> findByIdForUpdate(@Param("id") Long id);

    /** 사용자를 만들기 전에 사번이 이미 있는지 확인한다. */
    boolean existsByEmployeeNo(String employeeNo);

    /**
     * 사번·이름·부서 중 하나라도 {@code q}를 포함하는 승인된 사용자를 대소문자 구분 없이 찾는다.
     * 승인 대기 계정은 아직 서비스를 쓸 수 없으므로 캔버스 공유 초대 후보에서 뺀다(#228).
     * 이름순으로 정렬하고, 이름이 같으면 ID순으로 정렬한다.
     *
     * <p>{@code q}에 든 {@code %}, {@code _}는 와일드카드가 아니라 글자 그대로 찾는다.
     */
    @Query("""
            select u from User u
            where u.status = com.telescope.auth.user.entity.UserStatus.APPROVED
              and (lower(u.employeeNo) like lower(concat('%', :#{escape(#q)}, '%')) escape :#{escapeCharacter()}
                or lower(u.name) like lower(concat('%', :#{escape(#q)}, '%')) escape :#{escapeCharacter()}
                or lower(u.dept) like lower(concat('%', :#{escape(#q)}, '%')) escape :#{escapeCharacter()})
            order by u.name, u.id
            """)
    List<User> search(@Param("q") String q, Limit limit);

    /** 회원 관리 목록: 전체 회원을 최근 가입순으로. */
    List<User> findAllByOrderByIdDesc();

    /** 회원 관리 목록: 한 상태(예: 승인 대기)의 회원만 최근 가입순으로. */
    List<User> findAllByStatusOrderByIdDesc(UserStatus status);
}
