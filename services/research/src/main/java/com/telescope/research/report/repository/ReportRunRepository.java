package com.telescope.research.report.repository;

import com.telescope.research.report.entity.ReportRun;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Collection;
import java.util.List;
import java.util.Optional;

/** 보고서 묶음 실행 저장소(#830). */
public interface ReportRunRepository extends JpaRepository<ReportRun, Long> {

    /** 작업에 연결된 실행. 결과 저장과 작업 조회 권한에 쓴다. */
    Optional<ReportRun> findByJobId(Long jobId);

    /** 보고서의 실행을 묶음 차례로. */
    List<ReportRun> findByReportIdOrderByBundleIndex(Long reportId);

    /** 여러 보고서의 실행. 목록 응답에 쓴다. */
    List<ReportRun> findByReportIdInOrderByReportIdAscBundleIndexAsc(Collection<Long> reportIds);
}
