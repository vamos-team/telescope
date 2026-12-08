package com.telescope.research.job.repository;

import com.telescope.research.job.entity.JobOutbox;
import jakarta.persistence.LockModeType;
import jakarta.persistence.QueryHint;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.jpa.repository.QueryHints;

import java.util.List;
import java.util.Optional;

public interface JobOutboxRepository extends JpaRepository<JobOutbox, Long> {

    /**
     * 보낼 행(보내지도 버리지도 않은 행)을 오래된 순으로 잠그고 읽는다. 다른 트랜잭션이 잠근 행은 건너뛴다({@code FOR UPDATE SKIP LOCKED}).
     * research 파드가 여러 대여도 같은 행을 둘이 보내지 않는다. 트랜잭션 안에서 호출해야 한다.
     * 잠금 시간 힌트 {@code -2}는 Hibernate가 SKIP LOCKED로 바꾸는 값이다.
     */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @QueryHints(@QueryHint(name = "jakarta.persistence.lock.timeout", value = "-2"))
    @Query("select o from JobOutbox o where o.sentAt is null and o.discardedAt is null order by o.id")
    List<JobOutbox> findPendingForUpdate(Pageable page);

    /** 작업의 그 토픽 행. 작업 하나에 토픽마다 하나다. */
    Optional<JobOutbox> findByJobIdAndTopic(Long jobId, String topic);
}
