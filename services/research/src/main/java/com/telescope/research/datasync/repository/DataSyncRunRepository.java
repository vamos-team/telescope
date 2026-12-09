package com.telescope.research.datasync.repository;

import com.telescope.research.datasync.entity.DataSyncRun;
import com.telescope.research.job.entity.JobStatus;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.time.LocalDateTime;
import java.util.Collection;
import java.util.List;
import java.util.Optional;

/** 적재 실행 저장소. */
public interface DataSyncRunRepository extends JpaRepository<DataSyncRun, Long> {

    /** 가장 최근 실행. 이게 끝나지 않았으면 새로 시작하지 않는다. */
    Optional<DataSyncRun> findTopByOrderByIdDesc();

    /** 작업에 연결된 실행. 작업 하나에 실행 하나다({@code uk_data_sync_run_job}). */
    Optional<DataSyncRun> findByJobId(Long jobId);

    /** 최근 실행 목록(관리자 화면). */
    List<DataSyncRun> findTop20ByOrderByIdDesc();

    /** 작업이 끝났는데 아직 슬랙으로 알리지 않은 실행. 오래된 것부터. */
    @Query("select r from DataSyncRun r where r.notifiedAt is null "
            + "and r.jobId in (select j.id from Job j where j.status in :statuses) order by r.id")
    List<DataSyncRun> findUnnotified(@Param("statuses") Collection<JobStatus> statuses);

    /** 알림 보낼 권리를 가져간다. 이미 가져간 실행이면 0을 돌려준다. 트랜잭션 안에서 부른다. */
    @Modifying
    @Query("update DataSyncRun r set r.notifiedAt = :now where r.id = :id and r.notifiedAt is null")
    int claimNotification(@Param("id") Long id, @Param("now") LocalDateTime now);

    /** 가져간 권리를 돌려놓아 다음 확인 때 다시 보내게 한다. 트랜잭션 안에서 부른다. */
    @Modifying
    @Query("update DataSyncRun r set r.notifiedAt = null where r.id = :id")
    int releaseNotification(@Param("id") Long id);
}
